import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pysubs2
from scipy.io import wavfile
from scipy.signal import lfilter

from main import main, pair_files
from reactionsync.fingerprint import SR, coarse
from reactionsync.matching import candidates, choose, resolve_repeats
from reactionsync.media import probe, run, streams
from reactionsync.render import retime
from reactionsync.timeline import Clip, build, crop, validate


def signals():
    # A deterministic, nonmusical test signal. Microphone noise continues
    # during the two pauses to distinguish them from silence detection.
    rng = np.random.default_rng(123)
    a = lfilter([1.0], [1.0, -0.76], rng.normal(0, 1800, SR * 66)).astype("<i2")

    def part(t, d):
        return a[round(t * SR) : round((t + d) * SR)]

    b = np.concatenate(
        [
            part(1.25, 10.38),
            np.zeros(round(3.76 * SR)),
            part(11.63, 7),
            part(15.25, 8),
            part(38.5, 9.34),
            np.zeros(round(0.48 * SR)),
            part(47.84, 11),
        ]
    )
    return a, (0.7 * b + rng.normal(0, 380, len(b))).astype("<i2")


class TestTimeline(unittest.TestCase):
    def setUp(self):
        # Test runs must never write to the user's saved output location.
        config = patch("main.default_output", return_value=Path("OUTPUT"))
        config.start()
        self.addCleanup(config.stop)

    def test_crossing_cut_estimates(self):
        a = np.zeros(SR * 4)
        b = np.zeros(SR * 3)
        hits = np.array([[0.5, 0.0, 0.8], [1.5, 0.05, 0.2], [2.5, 0.0, 0.7]])
        with patch("reactionsync.timeline.boundary", side_effect=[(1.7, 1.7), (1.35, 1.35)]):
            clips = build(a, b, hits)
        self.assertEqual(clips[1].start, clips[0].end)
        with self.assertRaises(ValueError):
            validate([Clip(0, 1.7, 0), Clip(1.35, 3, 1.35)], 3)

    def test_pauses_skips_replay(self):
        a, b = signals()
        guesses, votes = coarse(a, b)
        hits = resolve_repeats(a, b, candidates(a, b, guesses, votes))
        clips = build(a, b, hits)
        expected = [
            (0, 1.25),
            (10.38, 11.63),
            (14.14, 11.63),
            (21.14, 15.25),
            (29.14, 38.50),
            (38.48, 47.84),
            (38.96, 47.84),
        ]
        self.assertEqual(len(expected), len(clips), clips)
        for i, (c, (t, src)) in enumerate(zip(clips, expected)):
            self.assertAlmostEqual(c.start, t, delta=0.075)
            self.assertAlmostEqual(c.source, src, delta=0.075)
            self.assertEqual(c.hold, i in (1, 5))
        self.assertAlmostEqual(clips[-1].end, len(b) / SR)
        for last, next_clip in zip(clips, clips[1:]):
            self.assertEqual(last.end, next_clip.start)

    def test_no_shared_audio(self):
        a, b = signals()
        silent = np.zeros_like(b)
        with self.assertRaises(ValueError):
            choose(candidates(a, silent, *coarse(a, silent)))

    def test_theme_recurrence(self):
        # Equal waveform scores in other episodes must not derail continuity.
        rows = [{20: 0.45}] * 3 + [{2200 * SR: 0.77, 20: 0.5}] * 90 + [{20: 0.55}] * 4
        hits = choose(rows)
        np.testing.assert_allclose(hits[:, 1], 20 / SR)

    def test_subtitle_hold_repeat(self):
        clips = [Clip(0, 5, 10), Clip(5, 8, 15, True), Clip(8, 11, 15), Clip(11, 17, 12)]
        subs = pysubs2.SSAFile()
        subs.append(pysubs2.SSAEvent(start=13000, end=16000, text="测试"))
        retime(subs, clips)
        self.assertEqual([(e.start, e.end) for e in subs], [(3000, 9000), (12000, 15000)])
        self.assertEqual(crop(clips, 6, 9), [Clip(0, 2, 15, True), Clip(2, 3, 15)])

    def test_pairing(self):
        with tempfile.TemporaryDirectory() as folder:
            a, b = Path(folder, "a"), Path(folder, "b")
            a.mkdir()
            b.mkdir()
            for filename in ["测试.mkv", "duplicate.mp4", "duplicate.mkv", "odd.avi"]:
                (a / filename).touch()
            for filename in ["测试.WAV", "duplicate.mp3", "miss.mov", "readme.txt"]:
                (b / filename).touch()
            jobs, issues = pair_files(a, b)
            self.assertEqual(jobs, [(a / "测试.mkv", b / "测试.WAV")])
            self.assertEqual(len(issues), 3)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
    def test_batch_subtitle_refresh_needs_matching_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = Path.cwd()
            try:
                os.chdir(tmp)
                src, rec = Path("ORIGINAL/样例.mkv"), Path("REACTIONS/样例.wav")
                src.parent.mkdir()
                rec.parent.mkdir()
                a, b = signals()
                wavfile.write("source.wav", SR, a)
                wavfile.write(rec, SR, b)
                run(
                    [
                        "ffmpeg",
                        "-v",
                        "error",
                        "-f",
                        "lavfi",
                        "-i",
                        "testsrc2=duration=66:size=192x108:rate=25",
                        "-i",
                        "source.wav",
                        "-c:v",
                        "libx264",
                        "-c:a",
                        "copy",
                        src,
                    ]
                )
                self.assertEqual(main(["--encoder", "cpu"]), 0)
                out = next(Path("OUTPUT").glob("*.mkv"))
                self.assertFalse(streams(probe(out), "subtitle"))
                src.with_suffix(".srt").write_text(
                    "1\n00:00:02,000 --> 00:00:05,000\n测试字幕\n", encoding="utf8"
                )
                self.assertEqual(main(["--subtitles-only"]), 0)
                self.assertEqual(len(streams(probe(out), "subtitle")), 1)
                before = out.read_bytes()
                wavfile.write(rec, SR, b[:-SR])
                self.assertEqual(main(["--subtitles-only"]), 1)
                self.assertEqual(before, out.read_bytes())
            finally:
                os.chdir(old)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
    def test_file_batch_audio_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = Path.cwd()
            try:
                os.chdir(tmp)
                a, b = signals()
                for folder in ["ORIGINAL", "REACTIONS"]:
                    Path(folder).mkdir()
                wavfile.write("source.wav", SR, a)
                wavfile.write("REACTIONS/片 名's.wav", SR, b)
                run(
                    [
                        "ffmpeg",
                        "-v",
                        "error",
                        "-f",
                        "lavfi",
                        "-i",
                        "testsrc2=duration=66:size=192x108:rate=25",
                        "-i",
                        "source.wav",
                        "-c:v",
                        "libx264",
                        "-c:a",
                        "aac",
                        "-b:a",
                        "48k",
                        "ORIGINAL/片 名's.mp4",
                    ]
                )
                self.assertEqual(main(["--encoder", "cpu"]), 0)
                out = next(Path("OUTPUT").glob("*.mkv"))
                result = probe(out)
                self.assertAlmostEqual(float(result["format"]["duration"]), len(b) / SR, delta=0.06)
                self.assertEqual(len(streams(result, "video")), 1)
                raw = run(["ffmpeg", "-v", "error", "-i", out, "-map", "0:a", "-f", "s16le", "-"])
                np.testing.assert_array_equal(np.frombuffer(raw, dtype="<i2"), b)
                orig = Path("ORIGINAL/片 名's.mp4")

                def frames(path):
                    data = run(
                        [
                            "ffmpeg",
                            "-v",
                            "error",
                            "-i",
                            path,
                            "-vf",
                            "scale=64:36,format=gray",
                            "-f",
                            "rawvideo",
                            "-",
                        ]
                    )
                    return np.frombuffer(data, dtype=np.uint8).astype("f").reshape(-1, 36 * 64)

                source = frames(orig)
                output = frames(out)
                for t, s in [
                    (2, 3.25),
                    (12, 11.63),
                    (18, 15.49),
                    (22, 16.11),
                    (30, 39.36),
                    (38.75, 47.84),
                    (45, 53.88),
                ]:
                    frame = output[round(t * 25)]
                    idx = round(s * 25)
                    self.assertLess(
                        np.min(abs(source[idx - 2 : idx + 3] - frame).mean(axis=1)), 2.0, (t, s)
                    )
                before = out.stat().st_mtime_ns
                self.assertEqual(main([]), 0)
                self.assertEqual(before, out.stat().st_mtime_ns)
                self.assertEqual(main(["--preview", "11", "2", "--encoder", "cpu"]), 0)
            finally:
                os.chdir(old)
