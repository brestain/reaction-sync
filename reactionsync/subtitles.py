"""Discover original subtitle tracks and map their cues to the recording clock."""

import re
import unicodedata
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import pysubs2
from pysubs2.formats.substation import SubstationFormat

from .media import probe, run, streams
from .runtime import checkpoint

TEXT_CODECS = {
    "ass",
    "ssa",
    "subrip",
    "webvtt",
    "mov_text",
    "text",
    "microdvd",
    "sami",
    "subviewer",
    "subviewer1",
    "mpl2",
    "pjs",
    "jacosub",
    "realtext",
    "stl",
    "vplayer",
}
TEXT_FILES = {
    ".ass": "ass",
    ".ssa": "ssa",
    ".srt": "srt",
    ".vtt": "vtt",
    ".webvtt": "vtt",
    ".sami": "sami",
    ".smi": "sami",
    ".ttml": "ttml",
    ".dfxp": "ttml",
    ".sub": None,
    ".txt": None,
}


@dataclass
class Track:
    path: Path
    title: str
    language: str = "und"
    default: bool = False
    forced: bool = False


def key(s):
    return unicodedata.normalize("NFC", s).casefold()


def sidecars(original):
    """Only accept siblings with the exact video stem, independent of extension."""
    original = Path(original)
    base = key(original.stem)
    found = []
    for p in original.parent.iterdir():
        if key(p.stem) != base or p == original or not p.is_file():
            continue
        ext = p.suffix.lower()
        if ext not in TEXT_FILES and ext not in (".idx", ".sup"):
            # A text subtitle may have a nonstandard extension. Do not ask
            # the demuxer to open arbitrary neighbouring files or playlists.
            if p.stat().st_size > 64 * 1024 * 1024:
                continue
            with p.open("rb") as f:
                head = f.read(8192).replace(b"\x00", b"")
            if not re.search(rb"\d\d:\d\d[.,]\d+\s*-->\s*\d+|\[Script Info\]|WEBVTT", head, re.I):
                continue
        if ext == ".sub" and p.with_suffix(".idx").exists():
            continue
        found.append(p)
    return sorted(found, key=lambda p: key(p.name))


def spans(start, end, clips):
    """Map one half-open source interval to zero, one or many output intervals."""
    checkpoint()
    result = []
    for c in clips:
        if c.hold:
            # A frozen last frame precedes the cut. Do not advance to a cue
            # beginning exactly at the resume timestamp.
            if not start <= max(0.0, c.source - 1e-6) < end:
                continue
            s, e = c.start, c.end
        else:
            if start >= c.source + c.length or end <= c.source:
                continue
            s = c.start + max(0, start - c.source)
            e = c.start + min(c.length, end - c.source)
        if result and s - result[-1][1] < 0.002:
            result[-1] = (result[-1][0], e)
        else:
            result.append((s, e))
    return result


def retime(subs, clips):
    events = []
    for event in subs:
        for s, e in spans(event.start / 1000, event.end / 1000, clips):
            copy = event.copy()
            copy.start, copy.end = round(s * 1000), round(e * 1000)
            if copy.end > copy.start:
                events.append(copy)
    subs.events = sorted(events, key=lambda e: e.start)
    return subs


def read_text(path, rate):
    raw = path.read_bytes()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = raw.decode("utf-16")
    else:
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("gb18030")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    fmt = TEXT_FILES.get(path.suffix.lower())
    if fmt is None and re.search(r"(?m)^\s*\{\d+\}\{\d+\}", text):
        fmt = "microdvd"
    if fmt == "microdvd":
        # Frame-based MicroDVD may specify the frame rate in its first line.
        if not re.match(r"\s*\{[01]\}\{[01]\}\s*\d+(?:\.\d+)?\s*(?:\n|$)", text):
            return pysubs2.SSAFile.from_string(text, format_=fmt, fps=float(Fraction(rate)))
        return pysubs2.SSAFile.from_string(text, format_=fmt, strict_fps_inference=False)
    return pysubs2.SSAFile.from_string(text, format_=fmt)


class RecordingASS(SubstationFormat):
    """FFmpeg accepts hours past the default ASS writer's 9:59:59.99 limit."""

    @staticmethod
    def ms_to_timestamp(requested_ms: int) -> str:
        total, cs = divmod((max(0, requested_ms) + 5) // 10, 100)
        minutes, s = divmod(total, 60)
        h, m = divmod(minutes, 60)
        return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def save_text(subs, dest):
    with dest.open("w", encoding="utf8") as fh:
        RecordingASS.to_file(subs, fh, "ass")


def prepare(original, info, clips, work, choice, progress):
    """None means all tracks. An explicit selection is a zero-based original index."""
    if choice == -1:
        return []
    tracks = streams(info, "subtitle")
    if choice is not None and not 0 <= choice < len(tracks):
        raise ValueError(f"原片没有第 {choice + 1} 条字幕")
    external = sidecars(original) if choice is None else []
    if not external and not tracks:
        return []
    progress("调整字幕时间", 0.0)
    video = streams(info, "video")[0]
    rate = video.get("avg_frame_rate", "0/0")
    if rate in ("0/0", "0/1"):
        rate = video["r_frame_rate"]
    result = []

    def add(subs, title, lang="und", default=False, forced=False):
        if not subs.events:
            raise ValueError(f"{title} 没有可读字幕，请检查格式和字符编码")
        retime(subs, clips)
        if not subs.events:
            progress(f"{title} 在所选画面中没有字幕，已略过", 0.0)
            return
        dest = work / f"synced-{len(result)}.ass"
        save_text(subs, dest)
        result.append(Track(dest, title, lang, default, forced))

    def add_bitmap(path, index, origin, title, lang, default, forced=False):
        from .bitmap import convert

        dest = work / f"synced-{len(result)}.mkv"
        try:
            included = convert(path, index, origin, clips, dest)
        except ModuleNotFoundError as exc:
            raise ValueError(
                "图片字幕需要 PyAV，请使用批量合成.cmd 或安装 requirements.txt。"
            ) from exc
        except (ValueError, KeyError, IndexError, OSError) as exc:
            raise ValueError(f"无法处理图片字幕 {title}。{exc}") from exc
        if included:
            result.append(Track(dest, title, lang, default, forced))

    for path in external:
        if path.suffix.lower() in (".sup", ".idx"):
            bitmaps = streams(probe(path), "subtitle")
            for i, sub in enumerate(bitmaps):
                label = path.name if len(bitmaps) == 1 else f"{path.name} #{i + 1}"
                add_bitmap(
                    path,
                    i,
                    0,
                    "外挂 · " + label,
                    sub.get("tags", {}).get("language", "und"),
                    not result,
                )
            continue
        try:
            subs = read_text(path, rate)
        except (ValueError, UnicodeError, pysubs2.exceptions.FormatAutodetectionError) as exc:
            if path.suffix.lower() == ".txt":
                progress(f"{path.name} 不是可识别的时间轴字幕，已略过", 0.0)
                continue
            raise ValueError(
                f"无法解析外挂字幕 {path.name}，请检查格式或转为 UTF-8。{exc}"
            ) from exc
        add(subs, "外挂 · " + path.name, default=not result)

    # Demux the selected tracks in a single pass through long originals.
    extracted = []
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-i", original]
    for i, track in enumerate(tracks):
        if choice is not None and choice != i:
            continue
        codec = track["codec_name"]
        if codec in ("hdmv_pgs_subtitle", "dvd_subtitle"):
            extracted.append((i, track, None))
            continue
        if codec not in TEXT_CODECS:
            message = f"未封装第 {i + 1} 条原片字幕，暂不支持 {codec}"
            if choice is not None:
                raise ValueError(message)
            progress(message, 0.0)
            continue
        path = work / f"embedded-{i}.ass"
        cmd += ["-map", f"0:s:{i}", "-c:s", "copy" if codec == "ass" else "ass", path]
        extracted.append((i, track, path))
    if any(path is not None for _, _, path in extracted):
        run(cmd)
    for i, track, path in extracted:
        tags = track.get("tags", {})
        flags = track.get("disposition", {})
        title = tags.get("title") or f"原片字幕 {i + 1}"
        if path is None:
            add_bitmap(
                original,
                i,
                float(info["format"].get("start_time", 0)),
                title,
                tags.get("language", "und"),
                bool(flags.get("default")),
                bool(flags.get("forced")),
            )
            continue
        subs = pysubs2.load(str(path), encoding="utf-8-sig")
        if not subs.events:
            progress(f"{title} 是空轨，已略过", 0.0)
            continue
        add(
            subs,
            title,
            tags.get("language", "und"),
            bool(flags.get("default")),
            bool(flags.get("forced")),
        )
    if result:
        default = next((s for s in result if s.default), result[0])
        for s in result:
            s.default = s is default
        progress(f"封装 {len(result)} 条字幕，默认显示 {default.title}", 0.0)
    return result


def mux_args(original, tracks, first):
    inputs, maps = [], []
    for i, track in enumerate(tracks):
        inputs += ["-i", track.path]
        stream = f"s:{i}"
        flags = ["default"] if track.default else []
        if track.forced:
            flags.append("forced")
        maps += [
            "-map",
            f"{first + i}:s:0",
            f"-disposition:{stream}",
            "+".join(flags) or "0",
            f"-metadata:s:{stream}",
            "title=" + track.title,
            f"-metadata:s:{stream}",
            "language=" + track.language,
        ]
    if tracks:
        # Map the original's font attachments once, independently of track count.
        inputs += ["-t", "0.001", "-i", original]
        maps += ["-c:s", "copy", "-map", f"{first + len(tracks)}:t?", "-c:t", "copy"]
    return inputs, maps
