"""One-file and folder runs shared by the desktop window and its tests."""

import shutil
import traceback
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from time import monotonic

from main import arguments, output_stem, pair_files, process

from .analysis import stamp
from .runtime import Cancelled, checkpoint


@dataclass(frozen=True)
class Selection:
    original: Path
    reaction: Path
    output: Path
    batch: bool

    def pairs(self):
        for name, path in (("原画", self.original), ("Reaction", self.reaction)):
            if self.batch and not path.is_dir():
                raise ValueError(f"找不到{name}目录，请重新选择。")
            if not self.batch and not path.is_file():
                raise ValueError(f"找不到{name}文件，请重新选择。")
        if self.original.samefile(self.reaction):
            raise ValueError(
                "请选择两个不同的目录。" if self.batch else "请选择两个不同的媒体文件。"
            )
        if self.output.exists() and not self.output.is_dir():
            raise ValueError("输出位置不是文件夹，请更改输出目录。")
        return pair_files(self.original, self.reaction)

    def destination(self, src):
        number = 1
        while True:
            path = self.output / (output_stem(src, number) + ".mkv")
            if self.batch or not path.exists():
                return path, number
            number += 1


@dataclass(frozen=True)
class Result:
    status: str
    detail: str
    level: str
    file: Path | None = None


# These are stage boundaries, not a time estimate. Within the encoding stage
# the worker advances by the actual output timestamp reported by FFmpeg.
STAGES = {
    "读取原片音轨": 0.02,
    "读取录播音轨": 0.05,
    "提取声音指纹": 0.08,
    "原片指纹索引已建立": 0.11,
    "通过波形核对位置": 0.14,
    "排查重复片头片尾，细化跳播边界": 0.17,
    "已读取匹配的同步时间表": 0.18,
    "调整字幕时间": 0.19,
    "画面时间戳检查通过": 0.995,
}


def run_selection(selection, notify):
    """Run synchronously on a worker thread. notify takes status, detail and fraction."""
    if not all(shutil.which(tool) for tool in ("ffmpeg", "ffprobe")):
        raise ValueError("找不到 FFmpeg 或 ffprobe，请检查程序目录或 PATH。")
    pairs, issues = selection.pairs()
    folder = selection.output
    folder.mkdir(exist_ok=True, parents=True)
    args = arguments(["--output", str(folder)])
    counts = Counter()
    failures = []
    warnings = []
    total = len(pairs)
    record = folder / "合成记录.log"

    def write(text):
        with record.open("a", encoding="utf8") as fh:
            fh.write(f"{datetime.now():%Y-%m-%d %H:%M:%S}  {text}\n")

    write(f"窗口合成　配对成功 {total} 组　待处理异常 {len(issues)} 组")
    for issue in issues:
        write(issue)
    if not pairs:
        return Result("没有可合成的同名媒体", "请核对两个目录的文件名和合成记录。", "error")

    for index, (src, rec) in enumerate(pairs):
        checkpoint()
        dest, number = selection.destination(src)
        start = None
        prefix = f"{index + 1} / {total}　" if selection.batch else ""
        write(f"[{index + 1}/{total}] {src} + {rec}")

        def report(stage, fraction, detail=None):
            notify(prefix + stage, detail or src.name, (index + fraction) / total)

        def log(msg):
            write(msg)
            if msg in STAGES:
                report(msg, STAGES[msg])
            if msg.startswith(("需要复核", "未封装", "注意　")):
                warnings.append(msg)

        def update(msg, fraction):
            nonlocal start
            if msg == "合成视频":
                if start is None:
                    start = monotonic()
                detail = dest.name
                if fraction >= 0.001 and monotonic() - start > 3:
                    eta = (monotonic() - start) * (1 - fraction) / fraction
                    detail = f"本片预计剩余 {stamp(eta)[:-4]}　{detail}"
                report("正在合成视频", 0.20 + 0.79 * fraction, detail)
            elif "重试" in msg or "改用 CPU" in msg:
                start = None
                report("重新合成", 0.18, msg)
            elif msg.startswith("封装 "):
                report("封装字幕", 0.195, msg)

        report("检查媒体", 0)
        try:
            status = process(src, rec, args, log, on_progress=update, number=number)
        except Cancelled:
            write("合成已取消")
            raise
        except Exception as exc:
            status = "失败"
            failures.append(str(exc).strip() or type(exc).__name__)
            write(f"{src.name} 合成失败　{exc}\n{traceback.format_exc()}")
        write(status)
        counts[status] += 1
        if status != "失败":
            report(status, 1)

    summary = "　".join(f"{key} {value} 组" for key, value in counts.items())
    write(summary)
    if not selection.batch:
        if failures:
            return Result("合成失败", failures[0], "error")
        if counts["需复核"]:
            return Result(
                "合成完成，需复核", warnings[-1] if warnings else "请查看合成记录。", "warn", dest
            )
        if counts["已跳过"]:
            return Result("同名文件已存在", "已保留现有文件。", "warn")
        return Result("合成完成", dest.name, "ok", dest)
    if issues:
        summary += f"　配对异常 {len(issues)} 组"
    if failures or issues or counts["需复核"]:
        return Result(
            summary, "请打开合成记录查看详情。", "error" if len(failures) == total else "warn"
        )
    return Result("批量处理完成", summary, "ok")
