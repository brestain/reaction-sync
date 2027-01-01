import importlib.util
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from struct import pack
from unittest.mock import patch

import numpy as np
import pysubs2
from scipy.io import wavfile

from reactionsync.media import probe, run, streams
from reactionsync.render import packet_hashes, render, unexpected_gaps, update_subtitles
from reactionsync.subtitles import read_text, save_text, sidecars, spans
from reactionsync.timeline import Clip

CLIPS = [
    Clip(0, 5, 0),
    Clip(5, 8, 5, True),
    Clip(8, 12, 5),
    Clip(12, 18, 3),
    Clip(18, 20, 13),
]


def srt(word):
    return (
        f"1\n00:00:03,000 --> 00:00:08,000\n{word}\n\n"
        "2\n00:00:10,000 --> 00:00:11,000\n会被跳过\n\n"
    )


def packets(path, track):
    stats = json.loads(
        run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_packets",
                "-select_streams",
                f"s:{track}",
                "-show_entries",
                "packet=pts_time,duration_time",
                "-of",
                "json",
                path,
            ]
        )
    )
    return [(float(p["pts_time"]), float(p.get("duration_time", 0))) for p in stats["packets"]]


def pgs():
    # One opaque 4-by-2 rectangle displayed at 3 s and cleared at 8 s.
    def seg(typ, data, t=3):
        return b"PG" + pack(">IIBH", 90000 * t, 0, typ, len(data)) + data

    pcs = pack(">HHBHBBBB", 1920, 1080, 16, 1, 128, 0, 0, 1) + pack(">HBBHH", 0, 0, 0, 100, 600)
    window = pack(">BBHHHH", 1, 0, 100, 600, 4, 2)
    palette = bytes([0, 0, 1, 235, 128, 128, 255])
    bitmap = bytes([1, 1, 1, 1, 0, 0] * 2)
    obj = (
        pack(">HBB", 0, 0, 192) + (len(bitmap) + 4).to_bytes(3, "big") + pack(">HH", 4, 2) + bitmap
    )
    clear = pack(">HHBHBBBB", 1920, 1080, 16, 2, 0, 0, 0, 0)
    return (
        seg(22, pcs)
        + seg(23, window)
        + seg(20, palette)
        + seg(21, obj)
        + seg(128, b"")
        + seg(22, clear, 8)
        + seg(128, b"", 8)
    )


class SubtitleTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src = self.root / "试片.01.mkv"
        self.rec = self.root / "录播.wav"
        self.out = self.root / "导出.mkv"

    def test_names_and_formats(self):
        self.src.touch()
        for name in [
            "试片.010.srt",
            "试片.01.SRT",
            "试片.01.en.vtt",
            "试片.01.bak.ass.old",
            "试片.01.cht.sub",
            "试片.01.txt",
            "试片.01.未知",
        ]:
            (self.root / name).touch()
        self.src.with_suffix(".未知").write_text(srt("内容检测"), encoding="utf8")
        self.src.with_suffix(".SRT").write_text(srt("中文"), encoding="gb18030")
        (self.root / "试片.01.vtt").write_text(
            "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nYes\n", encoding="utf-16"
        )
        (self.root / "试片.01.sub").write_text("{24}{48}第一行|第二行", encoding="utf8")
        (self.root / "子目录").mkdir()
        (self.root / "子目录" / "试片.01.ass").touch()
        found = sidecars(self.src)
        self.assertEqual(
            found, [self.src.with_suffix(ext) for ext in (".SRT", ".sub", ".txt", ".vtt", ".未知")]
        )
        self.assertEqual(read_text(found[0], "24")[0].text, "中文")
        self.assertEqual(read_text(found[4], "24")[0].text, "内容检测")
        self.assertEqual(read_text(found[1], "24")[0].start, 1000)
        self.assertEqual(read_text(found[3], "24")[0].text, "Yes")

    def test_hold_edges(self):
        self.assertEqual(spans(3, 5, CLIPS), [(3, 8), (12, 14)])
        self.assertEqual(spans(5, 8, CLIPS), [(8, 11), (14, 17)])
        self.assertEqual(spans(10, 11, CLIPS), [])

    @unittest.skipUnless(shutil.which("ffprobe"), "ffprobe required")
    def test_long_recording(self):
        subs = pysubs2.SSAFile()
        subs.append(pysubs2.SSAEvent(start=36000100, end=36002100, text="十小时"))
        dest = self.root / "long.ass"
        save_text(subs, dest)
        self.assertEqual(packets(dest, 0), [(36000.1, 2.0)])
        self.assertEqual(read_text(dest, "24")[0].start, 36000100)

    def test_frame_check(self):
        f = self.root / "points"
        pts = np.r_[np.arange(0, 5, 0.04), np.arange(8, 20, 0.04)]
        np.savetxt(f, pts * 1e6, fmt="%.0f")
        self.assertEqual(unexpected_gaps(f, CLIPS, 25), [])
        np.savetxt(f, pts[(pts < 9) | (pts > 10)] * 1e6, fmt="%.0f")
        gaps = unexpected_gaps(f, CLIPS, 25)
        self.assertEqual(len(gaps), 1)
        self.assertGreater(gaps[0][1], 1)

    def source(self, bitmap=False):
        a = self.root / "english.srt"
        a.write_text(srt("first"), encoding="utf8")
        b = self.root / "chinese.srt"
        b.write_text(srt("第二条"), encoding="utf8")
        more = []
        if bitmap:
            raw = self.root / "inner.sup"
            raw.write_bytes(pgs())
            more = ["-i", raw]
        run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-copyts",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=size=192x108:duration=15:rate=25",
                "-i",
                a,
                "-i",
                b,
                *more,
                "-map",
                "0:v",
                "-map",
                "1:s",
                "-map",
                "2:s",
                *(["-map", "3:s", "-c:s:2", "copy"] if bitmap else []),
                "-c:v",
                "libx264",
                "-c:s:0",
                "ass",
                "-c:s:1",
                "srt",
                "-metadata:s:s:0",
                "title=English",
                "-metadata:s:s:0",
                "language=eng",
                "-metadata:s:s:1",
                "language=chi",
                "-disposition:s:0",
                "default",
                self.src,
            ]
        )
        wavfile.write(self.rec, 8000, np.zeros(160000, dtype="<i2"))

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg required")
    def test_retry_on_frame_gap(self):
        self.source()
        log = []
        with patch("reactionsync.render.unexpected_gaps", side_effect=[[(2, 1)], []]) as check:
            render(
                self.src,
                self.rec,
                self.out,
                CLIPS,
                encoder="cpu",
                progress=lambda msg, _: log.append(msg),
            )
        self.assertEqual(check.call_count, 2)
        self.assertTrue(any("24 秒预解码重试" in msg for msg in log))
        self.assertIn("画面时间戳检查通过", log)
        self.assertEqual(packets(self.out, 0), [(3.0, 8.0), (12.0, 5.0)])

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg required")
    def test_multiple_tracks_and_refresh(self):
        self.source()
        ext = self.src.with_suffix(".srt")
        ext.write_text(srt("后加的字幕"), encoding="utf8")
        render(self.src, self.rec, self.out, CLIPS, encoder="cpu")
        info = probe(self.out)
        tracks = streams(info, "subtitle")
        self.assertEqual(len(tracks), 3)
        self.assertEqual([t["disposition"]["default"] for t in tracks], [1, 0, 0])
        self.assertIn("外挂", tracks[0]["tags"]["title"])
        self.assertEqual(tracks[1]["tags"]["title"], "English")
        self.assertEqual(tracks[2]["tags"]["language"], "chi")
        self.assertEqual(streams(info, "audio")[0]["tags"]["title"], "Reaction")
        for i in range(3):
            self.assertEqual(packets(self.out, i), [(3.0, 8.0), (12.0, 5.0)])
        before = packet_hashes(self.out)
        ext.write_text(srt("修订版"), encoding="utf8")
        self.assertTrue(update_subtitles(self.src, self.out, CLIPS))
        self.assertEqual(before, packet_hashes(self.out))
        exported = run(["ffmpeg", "-v", "error", "-i", self.out, "-map", "0:s:0", "-f", "srt", "-"])
        self.assertEqual(exported.decode().count("修订版"), 2)
        self.assertNotIn("会被跳过", exported.decode())
        self.assertTrue(update_subtitles(self.src, self.out, CLIPS, 1))
        self.assertEqual(len(streams(probe(self.out), "subtitle")), 1)
        self.assertTrue(update_subtitles(self.src, self.out, CLIPS, -1))
        self.assertEqual(len(streams(probe(self.out), "subtitle")), 0)

    @unittest.skipUnless(shutil.which("ffmpeg") and importlib.util.find_spec("av"), "PyAV required")
    def test_pgs_internal_external_and_dvd(self):
        import av

        from reactionsync.bitmap import convert

        self.source(bitmap=True)
        self.src.with_suffix(".sup").write_bytes(pgs())
        render(self.src, self.rec, self.out, CLIPS, encoder="cpu")
        tracks = streams(probe(self.out), "subtitle")
        self.assertEqual(len(tracks), 4)
        for i in (0, 3):
            self.assertEqual(tracks[i]["codec_name"], "hdmv_pgs_subtitle")
            self.assertEqual(
                packets(self.out, i), [(3.0, 8.0), (11.0, 0.0), (12.0, 5.0), (17.0, 0.0)]
            )
        dvd = self.root / "dvd.mkv"
        run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-copyts",
                "-fix_sub_duration",
                "-i",
                self.src.with_suffix(".sup"),
                "-map",
                "0:s",
                "-c:s",
                "dvdsub",
                dvd,
            ]
        )
        dest = self.root / "retimed.mkv"
        self.assertTrue(convert(dvd, 0, 0, CLIPS, dest))
        with av.open(str(dest)) as f:
            st = f.streams.subtitles[0]
            packet = next(f.demux(st))
            obj = st.codec_context.decode2(packet)
            self.assertEqual(len(obj), 1)
            self.assertAlmostEqual(obj.end_display_time, 8000, delta=20)
            again = next(f.demux(st))
            self.assertEqual(again.pts, 12000)
            self.assertAlmostEqual(st.codec_context.decode2(again).end_display_time, 5000, delta=20)
