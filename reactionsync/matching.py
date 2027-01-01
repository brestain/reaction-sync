"""Find verified waveform matches, with continuity across duplicated opening themes."""

import numpy as np
from scipy import fft

from .fingerprint import SR
from .runtime import checkpoint


def correlate(a, b, centers, offsets, width=8000, radius=1600):
    """GCC-PHAT. Whiten each window to suppress loud voices and narrow-band noise."""
    taper = np.ones(width, "f")
    ramp = width // 8
    taper[:ramp] = taper[-ramp:][::-1] = np.linspace(0, 1, ramp)
    for k in range(0, len(centers), 256):
        checkpoint()
        sl = slice(k, k + 256)
        pos = centers[sl, None] + np.arange(-width // 2, width // 2)

        def spectrum(samples, idx):
            x = samples[idx.clip(0, len(samples) - 1)].astype("f")
            x -= x.mean(1, keepdims=True)
            y = fft.rfft(x * taper, workers=4)
            amp = abs(y)
            y /= amp + 1 + 0.012 * amp.mean(axis=1, keepdims=True)
            return y

        xy = spectrum(a, pos + offsets[sl, None]) * spectrum(b, pos).conj()
        c = fft.irfft(xy, workers=4)
        part = abs(np.concatenate([c[:, -radius:], c[:, : radius + 1]], axis=1))
        shift = part.argmax(axis=1)
        scores = part[np.arange(len(shift)), shift]
        yield offsets[sl] + shift - radius, scores


def verify(a, b, guesses):
    idx = np.array(list(guesses), dtype=np.int64)
    if not len(idx):
        return []
    shifts, scores = (
        np.concatenate(lst) for lst in zip(*correlate(a, b, idx[:, 0] * SR + SR // 2, idx[:, 1]))
    )
    return [(int(i), int(s), float(q)) for i, s, q in zip(idx[:, 0], shifts, scores) if q > 0.075]


def candidates(a, b, offsets, votes):
    guesses = set()
    # A second fingerprint from another episode may have as much support as the first.
    for i, j in zip(*np.where(votes >= 6)):
        d = int(round(float(offsets[i, j]) * SR))
        guesses.add((int(i), d))
    rows = [dict() for _ in votes]
    seen = [[] for _ in votes]
    for step in range(4):
        for i, d in guesses:
            seen[i].append(d)
        matches = verify(a, b, sorted(guesses))
        if not matches:
            break
        guesses = set()
        for i, s, q in matches:
            rows[i][s] = max(rows[i].get(s, 0), q)
        for i, s, q in matches:
            for sign in (-1, 1):
                for dist in (1, 2, 3, 5, 8):
                    j = i + sign * dist
                    if not 0 <= j < len(rows):
                        break
                    if any(abs(d - s) < SR * 0.10 for d in seen[j]):
                        if dist == 1:
                            break
                        continue
                    if dist > 1 and rows[j] and max(rows[j].values()) > 0.28:
                        break
                    # Also follow quiet audio even if no landmarks were found.
                    guesses.add((j, s))
                    seen[j].append(s)
    return rows


def penalty(d):
    ad = abs(d) / SR
    return min(ad * 7, 0.22) + min(0.11 * ad, 0.95) + min(0.002 * ad, 2.5)


def choose(rows):
    """Beam search over matches and dropouts. A jump has a cost, never a ban."""
    beam = [(0.0, None, None)]
    for i, row in enumerate(rows):
        checkpoint()
        if not row:
            continue
        pool = beam.copy()
        for shift, q in row.items():
            reward = min(1.0, (q - 0.065) * 6)
            value, path = max(
                (
                    (score - penalty(shift - d) if d is not None else score, chain)
                    for score, d, chain in beam
                ),
                key=lambda x: x[0],
            )
            pool.append((value + reward, shift, ((i + 0.5, shift / SR, q), path)))
        pool.sort(key=lambda x: -x[0])
        beam = []
        for item in pool:
            d = item[1]
            if item[0] < pool[0][0] - 5 or len(beam) >= 12:
                break
            if d is None or all(dd is None or abs(d - dd) > SR * 0.025 for _, dd, _ in beam):
                beam.append(item)
    chain = beam[0][-1]
    picked = []
    while chain:
        point, chain = chain
        picked.append(point)
    if len(picked) < min(3, len(rows)) or sum(p[2] for p in picked) < 0.45:
        raise ValueError("没有找到足够的共同原声，请确认文件、音轨与版本。")
    return np.array(picked[::-1])


def nearby_lag(a, b, i, sign, shift):
    """Look for an edit inside repeated music, near the preceding episode."""
    # An edit of several seconds can coincide with the start of a theme.
    # Probe that neighbourhood again, including lags outside the fine window.
    c = (i + 0.5 + sign * 2) * SR
    d = round(shift * SR)
    margin = 10 * SR
    try_offsets = np.arange(-margin, margin + 1, SR, dtype=np.int64) + d
    offsets, scores = next(
        correlate(a, b, np.full(len(try_offsets), round(c)), try_offsets, width=16000, radius=4200)
    )
    best = scores.argmax()
    return int(offsets[best]) if scores[best] > 0.09 else d


def resolve_repeats(a, b, rows):
    """Recheck neighbouring episodes when there are too many theme matches
    to retain in the fingerprint index. Genuine jumps remain possible.
    """
    for _ in range(3):
        path = choose(rows)
        extras = set()
        for (t, x, _), (u, y, _) in zip(path, path[1:]):
            if abs(x - y) < 500:
                continue
            for i, sign, shift in [(int(u), 1, x), (int(t), -1, y)]:
                for d in {round(shift * SR), nearby_lag(a, b, i, sign, shift)}:
                    for j in range(i, i + sign * 150, sign):
                        if not 0 <= j < len(rows):
                            break
                        if not any(abs(k - d) < 0.08 * SR for k in rows[j]):
                            extras.add((j, d))
        found = verify(a, b, sorted(extras))
        if not found:
            return path
        for i, s, q in found:
            rows[i][s] = max(rows[i].get(s, 0), q)
    return choose(rows)
