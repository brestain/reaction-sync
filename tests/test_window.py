import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox
from scipy.io import wavfile
from test_sync import signals

from main import arguments
from reactionsync.media import probe, run, streams
from reactionsync.settings import settings_path
from reactionsync.window import Window


class WindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyle("Fusion")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        old = Path.cwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, old)
        env = patch.dict(os.environ, APPDATA=str(self.root / "settings"))
        env.start()
        self.addCleanup(env.stop)
        self.rec = self.root / "录播" / "片段.wav"
        self.src = self.root / "原画" / "第 1 集.mkv"
        self.out = self.root / "自选目录"
        for folder in (self.rec.parent, self.src.parent, self.out):
            folder.mkdir()
        self.w = self.window()

    def window(self):
        w = Window()
        w.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        w.show()
        self.app.processEvents()
        self.addCleanup(w.close)
        return w

    def choose(self):
        with patch.object(
            QFileDialog, "getOpenFileName", side_effect=[(str(self.rec), ""), (str(self.src), "")]
        ) as browse:
            for row in self.w.rows:
                row.choose.click()
            self.assertEqual(browse.call_count, 2)
        with patch.object(QFileDialog, "getExistingDirectory", return_value=str(self.out)):
            self.w.change.click()

    def wait(self, condition, timeout=30):
        deadline = time.monotonic() + timeout
        while not condition():
            self.app.processEvents()
            time.sleep(0.01)
            if time.monotonic() > deadline:
                if self.w.worker:
                    self.w.worker.cancellation.cancel()
                    self.w.worker.wait(5000)
                    self.app.processEvents()
                self.fail(f"GUI timeout: {self.w.status.full} / {self.w.detail.full}")

    def test_persist_switch_drop_and_match(self):
        self.src.touch()
        self.rec.touch()
        self.src.with_suffix(".en.srt").touch()
        self.src.with_suffix(".ass").touch()
        self.choose()
        self.assertEqual(self.w.selection().original, self.src)
        self.assertIn("找到 1 个", self.w.caption.full)
        self.assertTrue(settings_path().is_file())
        self.assertEqual(arguments([]).output, self.out)
        self.assertEqual(arguments(["-o", "override"]).output, Path("override"))
        self.w.mode.button(1).click()
        self.w.rows[0].dropped.emit(self.rec.parent)
        self.w.rows[1].dropped.emit(self.src.parent)
        self.assertIn("匹配 0 组", self.w.status.full)
        self.assertEqual(self.w.output, self.out)
        self.w.mode.button(0).click()
        self.assertEqual(self.w.selection().reaction, self.rec)
        self.w.close()
        again = self.window()
        self.assertFalse(again.batch)
        self.assertEqual(again.output, self.out)
        self.assertEqual(again.paths[False], [None, None])

    def make_source(self):
        a, b = signals()
        wavfile.write("input.wav", 8000, a)
        wavfile.write(self.rec, 8000, b)
        run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=duration=66:size=320x192:rate=25",
                "-i",
                "input.wav",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-c:a",
                "copy",
                self.src,
            ]
        )

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg required")
    def test_single_and_batch_render(self):
        self.make_source()
        cue = "1\n00:00:02,000 --> 00:00:04,000\n测试\n"
        self.src.with_suffix(".srt").write_text(cue, encoding="utf8")
        self.src.with_suffix(".chs.srt").write_text(cue, encoding="utf8")
        self.rec.with_suffix(".srt").write_text(cue, encoding="utf8")
        self.choose()
        values = []
        self.w.bar.valueChanged.connect(values.append)
        with patch.object(QMessageBox, "exec", return_value=0):
            self.w.action.click()
            self.assertFalse(self.w.panel.isEnabled())
            self.wait(lambda: self.w.worker is None)
            self.assertEqual(self.w.status.full, "合成完成", self.w.detail.full)
            self.assertTrue(any(0 < x < 1000 for x in values))
            self.assertEqual(self.w.bar.value(), 1000)
            original = self.w.result_file
            self.assertEqual(len(streams(probe(original), "subtitle")), 1)
            before = original.read_bytes()
            self.w.set_source(0, self.rec)
            self.assertIn("(2)", self.w.detail.full)
            self.w.action.click()
            self.wait(lambda: self.w.worker is None)
            self.assertTrue(self.w.result_file.is_file())
            self.assertNotEqual(self.w.result_file, original)
            self.assertEqual(before, original.read_bytes())
            self.rec.rename(self.rec.parent / (self.src.stem + ".wav"))
            for name in ("第 2 集", "第 3 集"):
                shutil.copyfile(self.src, self.src.parent / (name + ".mkv"))
                shutil.copyfile(
                    self.rec.parent / (self.src.stem + ".wav"), self.rec.parent / (name + ".wav")
                )
            self.w.mode.button(1).click()
            with patch.object(
                QFileDialog,
                "getExistingDirectory",
                side_effect=[str(self.rec.parent), str(self.src.parent)],
            ):
                for row in self.w.rows:
                    row.choose.click()
            self.assertIn("待合成 2 组", self.w.status.full)
            self.w.action.click()
            self.wait(lambda: self.w.worker is None)
            self.assertIn("已完成 2 组", self.w.detail.full)
            self.assertIn("已跳过 1 组", self.w.detail.full)
            self.assertEqual(len(list(self.out.glob("*.mkv"))), 4)
            self.assertEqual(before, original.read_bytes())

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg required")
    def test_cancel_background_process(self):
        self.src.touch()
        self.rec.touch()
        self.choose()

        def slow(*args, **kwargs):
            run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-re",
                    "-f",
                    "lavfi",
                    "-i",
                    "color=duration=60",
                    "-f",
                    "null",
                    "-",
                ]
            )

        with (
            patch("reactionsync.jobs.process", side_effect=slow),
            patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes),
            patch.object(QMessageBox, "exec", return_value=0),
        ):
            self.w.action.click()
            self.wait(lambda: self.w.worker.cancellation.child is not None)
            proc = self.w.worker.cancellation.child
            self.w.action.click()
            self.wait(lambda: self.w.worker is None, timeout=6)
            self.assertIsNotNone(proc.poll())
            self.assertEqual(self.w.status.full, "合成已取消")
            self.assertTrue(self.w.panel.isEnabled())
            self.assertFalse(list(self.out.glob("*.mkv")))
