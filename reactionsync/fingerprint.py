"""Audio landmark search. Times in this module are relative to the media origin."""

import numpy as np
from scipy import fft, ndimage

from .runtime import checkpoint

SR = 8000
FPS = 64
HOP = SR // FPS
WINDOW = np.hanning(512).astype("f")


def landmarks(samples):
    """Pair prominent spectral peaks, independent of gain and absolute time."""
    size = max(0, (len(samples) - len(WINDOW)) // HOP + 1)
    for start in range(0, size, 8192):
        checkpoint()
        left = max(start - 16, 0)
        right = min(size, start + 8192 + 80)
        buf = samples[left * HOP : (right - 1) * HOP + len(WINDOW)]
        frames = np.lib.stride_tricks.sliding_window_view(buf, len(WINDOW))[::HOP]
        power = np.abs(fft.rfft(frames * WINDOW, workers=2)[:, 6:222])
        power *= np.sqrt(np.arange(6, 222, dtype="f"))
        mask = (power == ndimage.maximum_filter(power, size=(13, 13))) & (power > 150)
        # Limit density so loud commentary and noise do not flood the index.
        count = (len(power) + 15) // 16
        peaks = np.pad(power * mask, ((0, count * 16 - len(power)), (0, 0))).reshape(count, -1)
        cutoff = np.partition(peaks, -4, axis=1)[:, -4]
        times, freqs = np.nonzero(mask & (power >= cutoff.repeat(16)[: len(power), None]))
        first = np.searchsorted(times, times + 3)
        for step in range(7):
            j = np.minimum(first + step, len(times) - 1)
            dt = times[j] - times
            keep = (dt >= 3) & (dt < 64) & (times + left >= start) & (times + left < start + 8192)
            key = (freqs << 14) | (freqs[j] << 6) | dt
            yield key[keep].astype("i"), (times[keep] + left).astype("i")


def coarse(original, reaction, progress=lambda *args: None):
    """Vote for the most likely offsets in each second. Keep alternative matches."""
    chunks = list(landmarks(original))
    if not chunks:
        raise ValueError("原片音频太短")
    keys, times = (np.concatenate(v) for v in zip(*chunks))
    del chunks
    order = np.argsort(keys, kind="stable")
    index = np.empty(1 + (216 << 14), dtype="i")
    index[0] = 0
    np.cumsum(np.bincount(keys, minlength=len(index) - 1), out=index[1:])
    times = times[order]
    del keys, order
    progress("原片指纹索引已建立", 0.4)
    length = int(np.ceil(len(reaction) / SR))
    offsets = np.zeros((length, 4), "f")
    votes = np.zeros((length, 4), "i")
    batch = []

    def process():
        key, pos = (np.concatenate(v) for v in zip(*batch))
        first = index[key]
        n = index[key + 1] - first
        n[n > 80] = 0
        rows = np.arange(len(n)).repeat(n)
        if not len(rows):
            return
        m = first[rows] + np.arange(len(rows)) - (n.cumsum() - n)[rows]
        t = pos[rows].astype("int64")
        d = times[m] - t
        # Two overlapping bins reduce sensitivity to peak quantization.
        scale = 1 << 25
        for bias in (0, 2):
            codes = (t // FPS) * scale + (d + bias) // 4 + scale // 2
            codes, counts = np.unique(codes, return_counts=True)
            good = counts >= 3
            codes, counts = codes[good], counts[good]
            for c, v in zip(codes, counts):
                s, delta = divmod(int(c), scale)
                x = ((delta - scale // 2) * 4 - bias + 1.5) / FPS
                idx = np.argmin(abs(offsets[s] - x))
                if abs(offsets[s, idx] - x) > 0.1:
                    idx = votes[s].argmin()
                if v > votes[s, idx]:
                    offsets[s, idx] = x
                    votes[s, idx] = v

    for pair in landmarks(reaction):
        batch.append(pair)
        if len(batch) == 7:
            process()
            batch.clear()
    if batch:
        process()
    order = np.argsort(-votes, axis=1)
    return (np.take_along_axis(offsets, order, axis=1), np.take_along_axis(votes, order, axis=1))
