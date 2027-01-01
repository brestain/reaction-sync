"""Frame-accurate video assembly and subtitle retiming."""

import os
import subprocess
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from .media import probe, run, streams
from .runtime import checkpoint, subprocess_for_job
from .subtitles import mux_args, prepare
from .subtitles import retime as retime
from .timeline import Clip


def write_list(original, clips, path, origin=0.0, preroll=0.0):
    """Decode around each cut, keeping only the frames in the requested interval."""
    name = Path(original).resolve().as_posix().replace("'", "'\\''")
    if "\n" in name or "\r" in name:
        raise ValueError("文件名含有换行符")
    play = [c for c in clips if not c.hold]
    if clips[0].hold:
        # Previews may start in a pause followed by a seek. Hold the actual
        # paused frame, even when the next run is from a different scene.
        play.insert(0, Clip(0, min(0.045, clips[0].end), max(0, clips[0].source - 0.045)))
    items = ["ffconcat version 1.0"]
    intervals = []
    elapsed = 0.0
    for c in play:
        # An open HEVC GOP can refer to pictures discarded by a preceding
        # seek. Start early enough to decode through another random access
        # point. The first cut has no decoder state carried over from a seek.
        lead = min(c.source, preroll) if intervals else 0.0
        # Read past the cut so that delayed B-frames can be decoded. The
        # concat duration metadata (not the decode outpoint) limits display.
        items.extend(
            [
                f"file '{name}'",
                f"inpoint {c.source + origin - lead:.6f}",
                f"outpoint {c.at(c.end) + origin + 2.5:.6f}",
                f"duration {c.length + lead:.6f}",
            ]
        )
        intervals.append((elapsed, elapsed + lead, c.start - elapsed - lead))
        elapsed += round(c.length + lead, 6)
    path.write_text("\n".join(items) + "\n", encoding="utf8")

    def tree(points, clock, value):
        if len(points) == 1:
            return value(points[0])
        mid = len(points) // 2
        left = tree(points[:mid], clock, value)
        right = tree(points[mid:], clock, value)
        return f"if(lt({clock},{points[mid][0]:.6f}),{left},{right})"

    filters = ["select=concatdec_select"]
    if preroll:
        keep = tree(intervals, "t", lambda pt: f"gte(t,{pt[1]:.6f})")
        filters.append(f"select='{keep}'")
    delay = tree(intervals, "PTS*TB", lambda pt: f"{pt[2]:.6f}")
    filters.append(f"setpts='PTS+({delay})/TB'")
    return ",".join(filters)


def encode(args, work, duration, progress):
    with (work / "ffmpeg.log").open("w+b") as log:
        with subprocess_for_job(
            [
                "ffmpeg",
                "-nostdin",
                "-y",
                "-v",
                "warning",
                "-progress",
                "pipe:1",
                "-stats_period",
                "2",
                *map(str, args),
            ],
            stderr=log,
            stdout=subprocess.PIPE,
        ) as proc:
            try:
                for line in proc.stdout:
                    if line.startswith(b"out_time_us="):
                        value = line.strip().split(b"=")[1]
                        if value.lstrip(b"-").isdigit():
                            progress("合成视频", min(1.0, max(0.0, int(value) / 1e6 / duration)))
            except BaseException:
                proc.terminate()
                raise
            if proc.wait():
                log.seek(max(0, log.tell() - 2200))
                raise RuntimeError(log.read().decode("utf8", "replace"))


def unexpected_gaps(path, clips, fps):
    """Ignore planned stills, including the beginning or end of a preview."""
    pts = np.fromfile(path, dtype=np.int64, sep="\n") / 1_000_000
    if not len(pts):
        raise RuntimeError("没有解码出画面，无法检查时间轴")
    if np.any(np.diff(pts) < -0.002):
        raise RuntimeError("画面时间戳倒退，请检查原片时间轴")
    t = np.r_[0.0, pts, clips[-1].end]
    gaps = []
    limit = max(0.085, 2.1 / fps)
    for idx in np.flatnonzero(np.diff(t) > limit):
        a, b = t[idx : idx + 2]
        held = sum(max(0, min(c.end, b) - max(c.start, a)) for c in clips if c.hold)
        if b - a - held > limit:
            gaps.append((a, b - a - held))
    return gaps


def packet_hashes(path):
    return run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-i",
            path,
            "-map",
            "0:v:0",
            "-map",
            "0:a:0",
            "-c",
            "copy",
            "-f",
            "streamhash",
            "-hash",
            "sha256",
            "-",
        ]
    )


def update_subtitles(original, output, clips, subtitle=None, progress=lambda *args: None):
    """Only replace a previously rendered MKV after checking both media streams."""
    output = Path(output)
    if output.resolve() == Path(original).resolve():
        raise ValueError("不能覆盖原片")
    duration = clips[-1].end
    validate_output(probe(output), duration)
    with TemporaryDirectory(dir=output.parent, prefix=".subtitles-") as folder:
        work = Path(folder)
        dest = work / "result.mkv"
        tracks = prepare(original, probe(original), clips, work, subtitle, progress)
        if not tracks and subtitle != -1:
            progress("没有可添加的字幕，保留原成片", 0.0)
            return False
        ins, maps = mux_args(original, tracks, 1)
        progress("复制原成片的画面和音轨", 0.0)
        run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-nostdin",
                "-copyts",
                "-i",
                output,
                *ins,
                "-map",
                "0:v:0",
                "-map",
                "0:a:0",
                "-c:v",
                "copy",
                "-c:a",
                "copy",
                *maps,
                dest,
            ]
        )
        validate_output(probe(dest), duration, len(tracks))
        progress("核对更新前后的画面和音轨", 0.0)
        if packet_hashes(output) != packet_hashes(dest):
            raise RuntimeError("音视频数据校验不一致，未替换成片")
        checkpoint()
        os.replace(dest, output)
        return True


def render(
    original,
    reaction,
    output,
    clips,
    audio_track=0,
    subtitle=None,
    encoder="auto",
    offset=0.0,
    progress=lambda *args: None,
    preroll=None,
):
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.suffix.lower() != ".mkv":
        raise ValueError("输出请使用 .mkv 格式")
    if output.resolve() in (Path(original).resolve(), Path(reaction).resolve()):
        raise ValueError("不能覆盖输入素材")
    info = probe(original)
    video = streams(info, "video")[0]
    rec_info = probe(reaction)
    rec_start = float(rec_info["format"].get("start_time", 0))
    if preroll is None:
        preroll = 12.0 if video["codec_name"] == "hevc" else 0.0
    rate = video.get("avg_frame_rate", "0/0")
    if rate in ("0/0", "0/1") or not 1 <= float(Fraction(rate)) <= 120:
        rate = video["r_frame_rate"]
    ten = "10" in video["pix_fmt"] or "p010" in video["pix_fmt"]
    duration = clips[-1].end
    with TemporaryDirectory(dir=output.parent, prefix=".render-") as folder:
        work = Path(folder)
        dest = work / "result.mkv"
        source = work / "edit.ffconcat"
        vf = write_list(
            original, clips, source, float(info["format"].get("start_time", 0)), preroll=preroll
        )
        # Inspect the actual decoded frame timestamps before CFR duplication can
        # conceal broken seeks. The audit branch does not encode or save images.
        timestamps = work / "decoded.pts"
        vf = (
            f"[0:{video['index']}]{vf},split[cut][timing];"
            f"[timing]settb=AVTB[audit];[cut]fps={rate}:start_time=0,"
            f"tpad=stop_mode=clone:stop_duration={duration + 1:.5f}[picture]"
        )
        filters = work / "video.txt"
        filters.write_text(vf, encoding="utf8")
        ins = ["-f", "concat", "-safe", "0", "-segment_time_metadata", "1", "-i", source]
        if offset:
            ins += ["-ss", f"{offset:.6f}"]
        if rec_start:
            ins += ["-itsoffset", f"{-rec_start:.6f}"]
        ins += ["-i", reaction]
        maps = [
            "-map",
            "[picture]",
            "-map",
            f"1:a:{audio_track}",
            "-map_chapters",
            "-1",
            "-metadata:s:a:0",
            "title=Reaction",
        ]
        if offset:
            maps += [
                "-af",
                f"atrim=start={offset:.6f},asetpts=PTS-{offset:.6f}/TB",
                "-c:a",
                "aac",
                "-b:a",
                "256k",
            ]
        else:
            maps += ["-c:a", "copy"]
        tracks = prepare(original, info, clips, work, subtitle, progress)
        sub_inputs, sub_maps = mux_args(original, tracks, 2)
        ins += sub_inputs
        maps += sub_maps
        automatic = encoder == "auto"
        if automatic:
            try:
                run(
                    [
                        "ffmpeg",
                        "-v",
                        "error",
                        "-f",
                        "lavfi",
                        "-i",
                        "color=size=256x256:duration=0.1",
                        "-c:v",
                        "hevc_nvenc",
                        "-f",
                        "null",
                        "-",
                    ]
                )
                encoder = "nvenc"
            except RuntimeError:
                encoder = "cpu"
        gpu = encoder == "nvenc"
        cuda = (
            gpu
            and video["codec_name"] in ("hevc", "h264")
            and not (video["codec_name"] == "h264" and ten)
        )
        inputs = ["-copyts"]
        if cuda:
            inputs += ["-hwaccel", "cuda", "-hwaccel_output_format", "cuda"]
        if gpu:
            codec = [
                "-c:v",
                "hevc_nvenc",
                "-rc",
                "vbr",
                "-cq",
                "18",
                "-b:v",
                "0",
                "-preset",
                "p4",
                "-profile:v",
                "main10" if ten else "main",
                "-g",
                "120",
            ]
            if not cuda:
                codec += ["-pix_fmt", "p010le" if ten else "yuv420p"]
        else:
            codec = [
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "17",
                "-pix_fmt",
                "yuv420p10le" if ten else "yuv420p",
            ]
        try:
            encode(
                [
                    *inputs,
                    *ins,
                    "-/filter_complex",
                    filters,
                    *maps,
                    *codec,
                    "-t",
                    f"{duration:.6f}",
                    dest,
                    "-map",
                    "[audit]",
                    "-c:v",
                    "wrapped_avframe",
                    "-fps_mode",
                    "passthrough",
                    "-enc_time_base:v",
                    "filter",
                    "-stats_enc_pre",
                    timestamps,
                    "-stats_enc_pre_fmt",
                    "{pts}",
                    "-f",
                    "null",
                    "-",
                ],
                work,
                duration,
                progress,
            )
        except RuntimeError as error:
            if not (automatic and gpu):
                raise
            progress(f"显卡合成未成功，改用 CPU。{str(error)[-300:]}", 0.0)
            dest.unlink(missing_ok=True)
            return render(
                original,
                reaction,
                output,
                clips,
                audio_track,
                subtitle,
                "cpu",
                offset,
                progress,
                preroll,
            )
        validate_output(probe(dest), duration, len(tracks))
        gaps = unexpected_gaps(timestamps, clips, float(Fraction(rate)))
        if gaps:
            start, seconds = max(gaps, key=lambda pair: pair[1])
            message = f"发现 {len(gaps)} 处非计划画面间隔，最长 {seconds:.3f} 秒，位于录播第 {start + offset:.3f} 秒"
            if preroll < 24 and len([c for c in clips if not c.hold]) > 1:
                progress(message + "，改用 24 秒预解码重试", 0.0)
                dest.unlink(missing_ok=True)
                return render(
                    original,
                    reaction,
                    output,
                    clips,
                    audio_track,
                    subtitle,
                    "auto" if automatic else encoder,
                    offset,
                    progress,
                    24.0,
                )
            progress("需要复核，原片可能损坏或采用可变帧率。" + message, 0.0)
        else:
            progress("画面时间戳检查通过", 0.0)
        checkpoint()
        os.replace(dest, output)
        progress("输出校验通过", 0.0)


def validate_output(info, duration, subtitle_count=None):
    """A padded video can mask an unexpectedly short audio stream, or vice versa."""
    if subtitle_count is not None and len(streams(info, "subtitle")) != subtitle_count:
        raise RuntimeError("输出字幕轨道数量与计划不符")
    if abs(float(info["format"]["duration"]) - duration) > 0.25:
        raise RuntimeError("输出总时长与录播不一致")
    for kind, label in (("video", "视频"), ("audio", "音频")):
        tracks = streams(info, kind)
        if len(tracks) != 1:
            raise RuntimeError(f"输出{label}轨道验证失败")
        tag = tracks[0].get("tags", {}).get("DURATION")
        if tag:
            h, m, s = map(float, tag.split(":"))
            if abs(h * 3600 + m * 60 + s - duration) > 0.25:
                raise RuntimeError(f"输出{label}轨道时长与录播不一致")
