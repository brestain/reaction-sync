"""Translate waveform anchors into disjoint play and freeze intervals."""

from dataclasses import dataclass
from math import isfinite

import numpy as np

from .fingerprint import SR
from .matching import correlate


@dataclass
class Clip:
    start: float
    end: float
    source: float
    hold: bool = False

    @property
    def length(self):
        return self.end - self.start

    def at(self, t):
        return self.source if self.hold else self.source + t - self.start


def groups(hits):
    """Bound the offset error within each run, including gradual clock drift."""
    lo = hi = hits[0, 1]
    first = 0
    for i, d in enumerate(hits[:, 1]):
        lo, hi = min(lo, d), max(hi, d)
        if hi - lo > 0.018:
            yield hits[first:i]
            first, lo, hi = i, d, d
    yield hits[first:]


def edge(a, b, center, d, sign):
    # Check the original lag in short overlapping windows up to the last
    # supported frame. Reject isolated peaks in silence or commentary.
    times = center + sign * np.arange(-0.50, 1.51, 0.01)
    shifts, scores = next(
        correlate(
            a,
            b,
            np.rint(times * SR).astype("int64"),
            np.full(len(times), round(d * SR)),
            width=960,
            radius=64,
        )
    )
    ok = (abs(shifts - d * SR) <= 5) & (scores > 0.135)
    valid = np.flatnonzero(np.convolve(ok.astype(int), [1, 1, 1], "same") >= 2)
    if not len(valid):
        return center
    # Avoid going beyond the true boundary due to the half-window.
    return times[valid[-1]] - sign * 0.025


def boundary(a, b, left, right):
    t, x = left[-1, :2]
    u, y = right[0, :2]
    if abs(y - x) < 0.012:
        l = r = (t + u) / 2
    else:
        l = edge(a, b, t, x, 1)
        r = edge(a, b, u, y, -1)
        l = min(l, u + 0.42)
        r = max(r, t - 0.42)
    gap = r - l
    pause = x - y
    # If a short edit coincides with speech that masks the soundtrack,
    # do not freeze the whole speech and then skip the hidden scene.
    if abs(pause) < 1.5 and 1 + max(0, pause) < gap < 6:
        mid = (l + r) * 0.5
        hold = max(0, pause)
        return mid - hold * 0.5, mid + hold * 0.5
    if pause > 0.08 and abs(gap - pause) < 0.20:
        # A pause must resume at exactly the source time it froze on.
        mid = (l + r) * 0.5
        return mid - pause * 0.5, mid + pause * 0.5
    if gap < 0.23 or abs(pause) < 0.075:
        mid = min(max((l + r) * 0.5, t - 0.40), u + 0.40)
        return mid, mid
    return l, r


def build(a, b, hits):
    duration = len(b) / SR
    runs = list(groups(hits))
    clips = []
    start = max(0.0, -hits[0, 1])
    if hits[0, 0] > 2:
        start = max(start, edge(a, b, *hits[0, :2], -1))
    for i, run in enumerate(runs):
        d = float((np.min(run[:, 1]) + np.max(run[:, 1])) / 2)
        start = max(start, -d)
        if i + 1 < len(runs):
            end, next_start = boundary(a, b, run, runs[i + 1])
        else:
            end = next_start = duration
            if duration - run[-1, 0] > 2:
                end = edge(a, b, *run[-1, :2], 1)
        end = min(end, duration, len(a) / SR - d)
        # Tiny fragments that cannot display even one frame are dropped.
        if end - start > 0.046:
            prev = clips[-1].end if clips else 0.0
            if start > prev + 1e-6:
                frame = clips[-1].at(prev) if clips else start + d
                clips.append(Clip(prev, start, frame, True))
            clips.append(Clip(start, end, start + d))
        # Nearby changes can produce crossing estimates around a tiny run.
        # Dropping that run must never rewind the output clock.
        start = max(start, next_start, end)
    if not clips:
        raise ValueError("没有可用的同步片段")
    if duration > clips[-1].end:
        last = clips[-1]
        clips.append(Clip(last.end, duration, last.at(last.end), True))
    validate(clips, duration)
    return clips


def validate(clips, duration):
    """Make sure every instant of the recording is accounted for exactly once."""
    cursor = 0.0
    for clip in clips:
        if not all(map(isfinite, (clip.start, clip.end, clip.source))):
            raise ValueError("时间表中存在无效时间")
        if abs(clip.start - cursor) > 1e-6 or clip.length <= 0 or clip.source < -1e-6:
            raise ValueError(f"录播 {cursor:.3f} 秒处的剪辑时间不连续")
        cursor = clip.end
    if not clips or abs(cursor - duration) > 1e-6:
        raise ValueError("时间表未覆盖完整的录播音频")


def crop(clips, start, stop):
    return [
        Clip(
            max(c.start, start) - start, min(c.end, stop) - start, c.at(max(c.start, start)), c.hold
        )
        for c in clips
        if c.end > start and c.start < stop
    ]
