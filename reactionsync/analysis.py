"""Caching, analysis, quality checks and per-job reports."""

import csv
import json
from dataclasses import asdict
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np

from .fingerprint import SR, coarse
from .matching import candidates, resolve_repeats
from .media import audio, identity
from .timeline import Clip, build, validate


def stamp(t):
    seconds, ms = divmod(round(t * 1000), 1000)
    minutes, s = divmod(seconds, 60)
    h, m = divmod(minutes, 60)
    return f"{h:02d}:{m:02d}:{s:02d}.{ms:03d}"


def describe(clips, i):
    c = clips[i]
    if c.hold:
        return "定格", 0.0
    if not i:
        return "开始", 0.0
    prev = clips[i - 1]
    step = c.source - prev.at(prev.end)
    if abs(step) > 0.15:
        return ("跳过" if step > 0 else "回看"), step
    return ("恢复播放" if prev.hold else "校时"), step


def write_report(path, clips):
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(
            [
                "录播起点",
                "录播终点",
                "处理方式",
                "时长（秒）",
                "原片起点",
                "原片终点",
                "原片跳转（秒）",
            ]
        )
        for i, c in enumerate(clips):
            label, step = describe(clips, i)
            writer.writerow(
                [
                    stamp(c.start),
                    stamp(c.end),
                    label,
                    f"{c.length:.3f}",
                    stamp(c.source),
                    stamp(c.at(c.end)),
                    f"{step:.3f}",
                ]
            )


def save_json(path, data):
    with NamedTemporaryFile(mode="w", encoding="utf8", dir=path.parent, delete=False) as fh:
        tmp = Path(fh.name)
        json.dump(data, fh, indent=2, ensure_ascii=False)
    tmp.replace(path)


def analyze(
    src,
    rec,
    src_track,
    rec_track,
    folder,
    refresh=False,
    log=print,
    *,
    cached_only=False,
    report_name=None,
):
    folder.mkdir(exist_ok=True, parents=True)
    plan = folder / ((report_name or src.stem) + ".json")
    report = folder / ((report_name or src.stem) + ".csv")
    signature = [3, identity(src), identity(rec), src_track, rec_track]
    if plan.exists() and not refresh:
        try:
            doc = json.loads(plan.read_text(encoding="utf8"))
            if doc["signature"] == signature:
                clips = [Clip(**item) for item in doc["clips"]]
                validate(clips, doc["summary"]["duration"])
                log("已读取匹配的同步时间表")
                if not cached_only:
                    write_report(report, clips)
                return clips, doc["summary"]
        except (ValueError, KeyError, TypeError):
            pass
    if cached_only:
        raise ValueError(
            "没有与这组素材和音轨匹配的时间表，无法只更新字幕。请检查同步报告或重新合成。"
        )
    cache = Path(".sync-cache")
    log("读取原片音轨")
    a = audio(src, src_track, cache)
    log("读取录播音轨")
    b = audio(rec, rec_track, cache)
    log("提取声音指纹")
    offsets, votes = coarse(a, b, lambda msg, _: log(msg))
    log("通过波形核对位置")
    rows = candidates(a, b, offsets, votes)
    log("排查重复片头片尾，细化跳播边界")
    hits = resolve_repeats(a, b, rows)
    clips = build(a, b, hits)
    length = len(b) / SR
    verified = len(hits)
    coverage = min(verified / length, 1.0)
    if coverage < 0.05 and verified < 60:
        raise ValueError("相同原声过少，可能配对错误。请检查片源和音轨。")
    events = [describe(clips, i)[0] for i in range(len(clips))]
    gaps = np.diff(np.r_[0, hits[:, 0], length])
    summary = dict(
        duration=length,
        matches=verified,
        coverage=coverage,
        hold=sum(c.length for c in clips if c.hold),
        replay=events.count("回看"),
        skip=events.count("跳过"),
        max_anchor_gap=float(gaps.max()),
    )
    save_json(plan, dict(signature=signature, summary=summary, clips=[asdict(c) for c in clips]))
    write_report(report, clips)
    return clips, summary
