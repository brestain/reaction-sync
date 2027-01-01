"""Batch entry point for Windows and command-line use."""

import argparse
import math
import shutil
import sys
import traceback
import unicodedata
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from time import monotonic

from reactionsync.analysis import analyze, stamp
from reactionsync.media import probe, streams
from reactionsync.render import render, update_subtitles
from reactionsync.settings import default_output
from reactionsync.timeline import crop

VIDEO = ".mkv .mp4 .mov .m4v .avi .ts .m2ts .mts .flv .webm .mpg .mpeg .wmv .vob".split()
AUDIO = ".mp3 .m4a .mka .aac .flac .wav .opus .ogg .wma .ac3 .aiff .alac .m4b".split()


def scan(folder, extensions):
    result = defaultdict(list)
    for p in folder.iterdir():
        if p.is_file() and p.suffix.lower() in extensions:
            result[unicodedata.normalize("NFC", p.stem).casefold()].append(p)
    return result


def pair_files(source, reaction):
    if source.is_file() and reaction.is_file():
        return [(source, reaction)], []
    if not source.is_dir() or not reaction.is_dir():
        raise ValueError("请指定两个目录或两个文件，检查原片和录播路径是否存在。")
    originals = scan(source, VIDEO)
    recordings = scan(reaction, VIDEO + AUDIO)
    jobs = []
    issues = []
    for key in sorted(originals.keys() | recordings.keys()):
        a, b = originals[key], recordings[key]
        if len(a) == len(b) == 1:
            jobs.append((a[0], b[0]))
        else:
            reason = "缺少原片" if not a else "缺少录播" if not b else "同名文件冲突"
            issues.append(f"{reason}　" + ", ".join(p.name for p in sorted(a + b)))
    return jobs, issues


def seconds(value):
    parts = value.split(":")
    if not 1 <= len(parts) <= 3:
        raise argparse.ArgumentTypeError("请使用秒或 时:分:秒")
    total = 0.0
    for field in parts:
        try:
            n = float(field)
        except ValueError as exc:
            raise argparse.ArgumentTypeError("无效时间") from exc
        if n < 0 or not math.isfinite(n):
            raise argparse.ArgumentTypeError("时间必须是非负数")
        total = total * 60 + n
    return total


def arguments(argv=None):
    parser = argparse.ArgumentParser(description="根据录播里的原声重排原片画面，保留录播音轨。")
    parser.add_argument(
        "original", nargs="?", type=Path, default=Path("ORIGINAL"), help="原片目录或单个文件"
    )
    parser.add_argument(
        "reaction", nargs="?", type=Path, default=Path("REACTIONS"), help="录播目录或单个文件"
    )
    parser.add_argument("-o", "--output", type=Path, default=default_output(), help="输出目录")
    parser.add_argument("--analyze-only", action="store_true", help="仅计算时间表")
    parser.add_argument(
        "--preview",
        nargs=2,
        type=seconds,
        metavar=("开始", "时长"),
        help="按录播时间导出试片，单位为秒或 时:分:秒",
    )
    parser.add_argument(
        "--original-track", default=1, type=int, help="用于比对的原片音轨，从 1 开始"
    )
    parser.add_argument("--reaction-track", default=1, type=int, help="录播音轨，从 1 开始")
    parser.add_argument(
        "--subtitle",
        type=int,
        default=None,
        help="默认收录外挂和内挂，正数只选对应原片字幕轨，从 1 开始，0 关闭",
    )
    parser.add_argument(
        "--subtitles-only",
        action="store_true",
        help="复用原时间表，更新已有成片的内封字幕，不重新编码",
    )
    parser.add_argument("--encoder", choices=("auto", "cpu", "nvenc"), default="auto")
    parser.add_argument("--force", action="store_true", help="重新导出已有成片")
    parser.add_argument("--refresh", action="store_true", help="重新分析，不读取旧时间表")
    args = parser.parse_args(argv)
    if min(args.original_track, args.reaction_track) < 1 or (args.subtitle or 0) < 0:
        parser.error("音轨编号从 1 开始，字幕编号从 0 开始")
    if args.preview and (args.preview[1] <= 0 or args.analyze_only):
        parser.error("预览时长需大于 0，且不能同时仅分析")
    if args.subtitles_only and (args.analyze_only or args.force or args.refresh):
        parser.error("仅更新字幕不能同时重新分析或强制重编码")
    return args


def output_stem(src, number=1):
    suffix = f" ({number})" if number > 1 else ""
    return src.stem + " - Reaction" + suffix


def process(src, rec, args, log, *, on_progress=None, number=1):
    start = 0
    stem = output_stem(src, number)
    if args.preview:
        start, duration = args.preview
        stem += f" - 预览 {start:g}s+{duration:g}s"
    dest = args.output / (stem + ".mkv")
    if args.subtitles_only and not dest.is_file():
        log("没有对应成片，跳过　" + dest.name)
        return "已跳过"
    if dest.exists() and not args.subtitles_only and not args.analyze_only and not args.force:
        log("保留已有文件　" + dest.name)
        return "已跳过"
    info = probe(src)
    if not streams(info, "video"):
        raise ValueError("原片没有视频流")
    for data, num, label in (
        (info, args.original_track, "原片"),
        (probe(rec), args.reaction_track, "录播"),
    ):
        if len(streams(data, "audio")) < num:
            raise ValueError(f"{label}中找不到第 {num} 条音轨")
    clips, summary = analyze(
        src,
        rec,
        args.original_track - 1,
        args.reaction_track - 1,
        args.output / "同步报告",
        args.refresh,
        log,
        cached_only=args.subtitles_only,
        report_name=stem if number > 1 else None,
    )
    log(
        f"录播 {stamp(summary['duration'])}　有波形匹配的秒数占比 {summary['coverage']:.1%}　"
        f"定格 {summary['hold']:.1f} 秒　回看 {summary['replay']} 处　跳过 {summary['skip']} 处"
    )
    if summary["coverage"] < 0.5:
        log("注意　共同原声较少，请先查看同步报告和试片。")

    if args.analyze_only:
        return "已分析"
    if args.preview:
        if start >= clips[-1].end:
            raise ValueError("预览起点超出录播时长")
        clips = crop(clips, start, start + duration)
    sub = None if args.subtitle is None else args.subtitle - 1
    last = None
    review = False
    began = monotonic()

    def progress(msg, fraction):
        nonlocal last, began, review
        if msg.startswith(("需要复核", "未封装")):
            review = True
        if msg != last:
            if last == "合成视频" and on_progress is None:
                print("\r  100.0%   预计剩余 00:00:00     " if msg == "画面时间戳检查通过" else "")
            if msg == "合成视频":
                began = monotonic()
            log(msg)
            last = msg
        if on_progress is not None:
            on_progress(msg, fraction)
        elif fraction > 0:
            eta = (monotonic() - began) * (1 - fraction) / fraction
            print(f"\r  {fraction:6.1%}   预计剩余 {stamp(eta)[:-4]}     ", end="", flush=True)

    log("写入　" + dest.name)
    if args.subtitles_only:
        if not update_subtitles(src, dest, clips, sub, progress):
            return "已跳过"
        return "需复核" if review else "字幕已更新"
    try:
        render(src, rec, dest, clips, args.reaction_track - 1, sub, args.encoder, start, progress)
    finally:
        if on_progress is None:
            print()
    return "需复核" if review or summary["coverage"] < 0.5 else "已完成"


def main(argv=None):
    args = arguments(argv)
    if not all(shutil.which(name) for name in ("ffmpeg", "ffprobe")):
        print("请将 ffmpeg 和 ffprobe 加入 PATH，或放在程序目录下。")
        return 1
    jobs, issues = pair_files(args.original, args.reaction)
    args.output.mkdir(exist_ok=True, parents=True)
    record = args.output / "合成记录.log"

    def log(text):
        print("  " + text, flush=True)
        with record.open("a", encoding="utf8") as fh:
            fh.write(f"{datetime.now():%Y-%m-%d %H:%M:%S}  {text}\n")

    print(
        "\n  Reaction 合成    /    "
        + (
            "更新字幕"
            if args.subtitles_only
            else "分析时间轴"
            if args.analyze_only
            else "导出试片"
            if args.preview
            else "批量合成"
        )
    )
    log(f"配对成功 {len(jobs)} 组　待处理异常 {len(issues)} 组")
    for issue in issues:
        log(issue)
    if not jobs:
        log("请将同名文件分别放入 ORIGINAL 和 REACTIONS，扩展名可以不同。")
        return 1
    counts = defaultdict(int)
    for i, (src, rec) in enumerate(jobs, 1):
        print()
        log(f"[{i}/{len(jobs)}]  {src.name}  +  {rec.name}")
        try:
            status = process(src, rec, args, log)
        except Exception as exc:
            status = "失败"
            log(f"{src.stem} 合成失败　{exc}")
            with record.open("a", encoding="utf8") as fh:
                traceback.print_exc(file=fh)
        counts[status] += 1
        log(status)
    print()
    log("　".join(f"{k} {v} 组" for k, v in counts.items()))
    log("结果目录　" + str(args.output.resolve()))
    return int(bool(issues or counts["失败"]))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\n已取消。完成的成片和时间表将保留。")
        sys.exit(130)
    except (OSError, ValueError) as exc:
        print(exc)
        sys.exit(1)
