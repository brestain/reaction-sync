"""FFmpeg input, metadata and audio cache."""

import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path

import numpy as np

from .fingerprint import SR
from .runtime import subprocess_for_job


def run(args):
    with subprocess_for_job(
        list(map(str, args)), stdout=subprocess.PIPE, stderr=subprocess.PIPE
    ) as proc:
        stdout, stderr = proc.communicate()
    if proc.returncode:
        raise RuntimeError(stderr.decode("utf-8", "replace")[-1800:])
    return stdout


def probe(path):
    return json.loads(
        run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", path])
    )


def streams(info, kind):
    return [
        s
        for s in info["streams"]
        if s["codec_type"] == kind and not s.get("disposition", {}).get("attached_pic")
    ]


def identity(path):
    path = Path(path).resolve()
    st = path.stat()
    return [str(path), st.st_size, st.st_mtime_ns]


def audio(path, track, cache):
    cache = Path(cache)
    cache.mkdir(exist_ok=True, parents=True)
    key = hashlib.sha256(json.dumps([identity(path), track, SR, 1]).encode()).hexdigest()[:24]
    dest = cache / (key + ".s16")
    if not dest.exists():
        with tempfile.NamedTemporaryFile(dir=cache, delete=False) as tmp:
            temp = Path(tmp.name)
        try:
            run(
                [
                    "ffmpeg",
                    "-nostdin",
                    "-v",
                    "error",
                    "-y",
                    "-i",
                    path,
                    "-map",
                    f"0:a:{track}",
                    "-af",
                    f"aresample={SR}:async=1:first_pts=0:min_hard_comp=0.025",
                    "-ac",
                    "1",
                    "-f",
                    "s16le",
                    temp,
                ]
            )
            if temp.stat().st_size < SR:
                raise ValueError("音轨过短或为空")
            os.replace(temp, dest)
        finally:
            temp.unlink(missing_ok=True)
    return np.memmap(dest, mode="r", dtype="<i2")
