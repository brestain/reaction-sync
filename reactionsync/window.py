"""Local Windows application for single-file and paired-folder conversion."""

import os
from pathlib import Path

from PySide6.QtCore import Qt, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from main import AUDIO, VIDEO

from .appearance import STYLE, icon, symbol
from .jobs import Result, Selection, run_selection
from .runtime import Cancellation, Cancelled
from .settings import default_output, save_output
from .subtitles import sidecars

ROOT = Path(__file__).resolve().parent.parent


def line(parent=None, *, horizontal=True, margins=(0, 0, 0, 0), gap=0):
    layout = QHBoxLayout(parent) if horizontal else QVBoxLayout(parent)
    layout.setContentsMargins(*margins)
    layout.setSpacing(gap)
    return layout


def label(text, name):
    widget = QLabel(text)
    widget.setObjectName(name)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    return widget


def button(text, name, callback):
    widget = QPushButton(text)
    widget.setObjectName(name)
    widget.setCursor(Qt.CursorShape.PointingHandCursor)
    widget.clicked.connect(callback)
    return widget


def refresh(widget):
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()


class FitText(QLabel):
    def __init__(self, name="small"):
        super().__init__()
        self.full = ""
        self.setObjectName(name)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumHeight(22)

    def show_text(self, text, tip=None):
        self.full = str(text).replace("\n", " ")
        self.setToolTip(str(tip or text))
        self.setAccessibleName(self.full)
        self.fit()

    def fit(self):
        self.setText(
            self.fontMetrics().elidedText(self.full, Qt.TextElideMode.ElideMiddle, self.width())
        )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()


class Source(QFrame):
    """The complete row accepts a click or one file-system item."""

    browse = Signal()
    dropped = Signal(Path)

    def __init__(self, recording):
        super().__init__()
        self.recording = recording
        self.setObjectName("source")
        self.setAcceptDrops(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setMinimumHeight(80)
        row = line(self, margins=(18, 9, 16, 9), gap=16)
        row.addWidget(
            symbol("sound", 29, "#00796c") if recording else symbol("film", 29, "#3466b0")
        )
        texts = line(horizontal=False, gap=4)
        self.title = label("", "role")
        self.path = FitText()
        texts.addStretch()
        texts.addWidget(self.title)
        texts.addWidget(self.path)
        texts.addStretch()
        row.addLayout(texts, 1)
        self.choose = button("", "choose", self.browse.emit)
        self.choose.setFixedSize(104, 36)
        row.addWidget(self.choose)

    def display(self, batch, path):
        role = "Reaction" if self.recording else "原画"
        title = (
            ("Reaction 目录" if self.recording else "原画目录")
            if batch
            else ("Reaction 媒体" if self.recording else "原画视频")
        )
        self.title.setText(title)
        noun = "目录" if batch else "文件"
        self.choose.setText(("更换" if path else "选择") + noun)
        self.choose.setAccessibleName(self.choose.text()[:2] + role + noun)
        if batch:
            hint = "存放录播视频或音频的文件夹" if self.recording else "存放同名原画视频的文件夹"
        else:
            hint = (
                "选择或拖入录播视频或音频，使用其中的声音"
                if self.recording
                else "选择或拖入高清原片，使用其中的画面"
            )
        self.path.setObjectName("file" if path else "small")
        refresh(self.path)
        if path:
            self.path.show_text(path if batch else path.name, path)
        else:
            self.path.show_text(hint)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.pos()):
            self.browse.emit()
        super().mouseReleaseEvent(event)

    def dragEnterEvent(self, event):
        urls = event.mimeData().urls()
        if len(urls) == 1 and urls[0].isLocalFile():
            event.acceptProposedAction()
            self.setProperty("drop", True)
            refresh(self)

    def dragLeaveEvent(self, event):
        self.setProperty("drop", False)
        refresh(self)

    def dropEvent(self, event):
        self.setProperty("drop", False)
        refresh(self)
        self.dropped.emit(Path(event.mimeData().urls()[0].toLocalFile()))
        event.acceptProposedAction()


class Worker(QThread):
    changed = Signal(str, str, float)

    def __init__(self, selection):
        super().__init__()
        self.selection = selection
        self.cancellation = Cancellation()
        self.result = None

    def run(self):
        try:
            with self.cancellation.active():
                self.result = run_selection(self.selection, self.changed.emit)
        except Cancelled:
            self.result = Result("合成已取消", "已完成的文件会保留。", "cancel")
        except Exception as exc:
            self.result = Result("无法合成", str(exc) or type(exc).__name__, "error")


class Window(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("window")
        self.setWindowTitle("Reaction 合成")
        self.setWindowIcon(icon("brand"))
        self.setStyleSheet(STYLE)
        self.setMinimumSize(610, 500)
        self.resize(746, 520)
        self.batch = False
        self.paths = {False: [None, None], True: [None, None]}
        self.output = default_output().absolute()
        self.worker = None
        self.exit_after_stop = False
        self.result_file = None
        outer = line(self, horizontal=False)
        content = line(horizontal=False, margins=(30, 25, 30, 24))
        outer.addLayout(content, 1)
        header = line(gap=12)
        header.addWidget(symbol("brand", 36))
        header.addWidget(label("Reaction 合成", "title"))
        header.addStretch()
        self.segment = QFrame()
        self.segment.setObjectName("segment")
        modes = line(self.segment, margins=(4, 4, 4, 4), gap=2)
        self.mode = QButtonGroup(self)
        for i, (name, glyph) in enumerate([("单文件", "file"), ("批量合成", "batch")]):
            tab = button(name, "mode", lambda checked=False, batch=bool(i): self.switch(batch))
            tab.setCheckable(True)
            tab.setIcon(icon(glyph))
            self.mode.addButton(tab, i)
            modes.addWidget(tab)
        self.mode.button(0).setChecked(True)
        header.addWidget(self.segment)
        content.addLayout(header)
        content.addSpacing(24)
        self.panel = QFrame()
        self.panel.setObjectName("sources")
        inputs = line(self.panel, horizontal=False, margins=(3, 3, 3, 3))
        self.rows = [Source(True), Source(False)]
        for i, row in enumerate(self.rows):
            if i:
                rule = QFrame()
                rule.setObjectName("hairline")
                holder = line(margins=(18, 0, 18, 0))
                holder.addWidget(rule)
                inputs.addLayout(holder)
            row.browse.connect(lambda idx=i: self.pick_source(idx))
            row.dropped.connect(lambda path, idx=i: self.set_source(idx, path))
            inputs.addWidget(row, 1)
        content.addWidget(self.panel, 3)
        note = line(margins=(2, 9, 0, 0), gap=8)
        note.addWidget(symbol("caption", 17, "#576f7e"))
        self.caption = FitText()
        note.addWidget(self.caption, 1)
        content.addLayout(note)
        content.addSpacing(16)
        out_title = line(gap=12)
        out_title.addWidget(label("输出目录", "role"))
        out_title.addWidget(label("更改后自动保存", "small"))
        out_title.addStretch()
        self.open = button("打开目录", "link", self.open_output)
        self.open.setIcon(icon("open", "#006e63"))
        out_title.addWidget(self.open)
        content.addLayout(out_title)
        content.addSpacing(6)
        self.target = QFrame()
        self.target.setObjectName("output")
        out_field = line(self.target, margins=(14, 7, 8, 7), gap=10)
        out_field.addWidget(symbol("folder", 20))
        self.location = FitText("file")
        out_field.addWidget(self.location, 1)
        self.change = button("更改", "change", self.pick_output)
        self.change.setAccessibleName("更改输出目录")
        out_field.addWidget(self.change)
        content.addWidget(self.target)

        footer = QFrame()
        footer.setObjectName("footer")
        strip = line(footer, margins=(30, 18, 30, 18), gap=28)
        progress = line(horizontal=False, gap=6)
        top = line(gap=10)
        self.status = FitText("status")
        self.percent = label("0%", "percent")
        top.addWidget(self.status, 1)
        top.addWidget(self.percent)
        progress.addLayout(top)
        self.bar = QProgressBar()
        self.bar.setAccessibleName("总合成进度")
        self.bar.setRange(0, 1000)
        self.bar.setFixedHeight(8)
        self.bar.setTextVisible(False)
        progress.addWidget(self.bar)
        self.detail = FitText()
        progress.addWidget(self.detail)
        strip.addLayout(progress, 1)
        self.action = button("确定并开始", "primary", self.activate)
        self.action.setFixedSize(158, 48)
        strip.addWidget(self.action)
        outer.addWidget(footer)
        self.action.setDefault(True)
        self.show_selection()
        self.rows[0].choose.setFocus()

    def switch(self, batch):
        if self.worker or self.batch == batch:
            return
        self.batch = batch
        self.mode.button(int(batch)).setChecked(True)
        self.show_selection()

    def pick_source(self, idx):
        path = self.paths[self.batch][idx]
        folder = path if self.batch else (path.parent if path else None)
        folder = folder or ROOT / ("REACTIONS" if idx == 0 else "ORIGINAL")
        title = self.rows[idx].title.text()
        if self.batch:
            chosen = QFileDialog.getExistingDirectory(self, "选择" + title, str(folder))
        else:
            extensions = VIDEO + AUDIO if idx == 0 else VIDEO
            mask = " ".join("*" + ext for ext in extensions)
            chosen, _ = QFileDialog.getOpenFileName(
                self, "选择" + title, str(folder), f"{title} ({mask})"
            )
        if chosen:
            self.set_source(idx, Path(chosen))

    def set_source(self, idx, path):
        if self.worker:
            return
        if self.batch and not path.is_dir():
            self.message("请选择文件夹", "批量合成需要两个目录。", "warn")
            return
        if not self.batch and (
            not path.is_file() or path.suffix.lower() not in (VIDEO + AUDIO if idx == 0 else VIDEO)
        ):
            self.message(
                "文件类型不匹配",
                "请选择录播视频或音频。" if idx == 0 else "请选择原画视频。",
                "warn",
            )
            return
        self.paths[self.batch][idx] = path
        self.show_selection()

    def pick_output(self):
        chosen = QFileDialog.getExistingDirectory(self, "选择输出目录", str(self.output))
        if chosen:
            try:
                save_output(chosen)
            except OSError as exc:
                QMessageBox.warning(self, "无法保存输出目录", str(exc))
                return
            self.output = Path(chosen)
            self.show_selection()

    def open_output(self):
        try:
            self.output.mkdir(exist_ok=True, parents=True)
            self.launch(self.output)
        except OSError as exc:
            QMessageBox.warning(self, "无法打开目录", str(exc))

    def launch(self, path):
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            QMessageBox.warning(self, "无法打开", f"请检查文件和默认打开方式。\n{path}")

    def selection(self):
        rec, src = self.paths[self.batch]
        return Selection(src, rec, self.output, self.batch)

    def show_selection(self):
        self.result_file = None
        rec, src = self.paths[self.batch]
        for row, path in zip(self.rows, (rec, src)):
            row.display(self.batch, path)
        self.location.show_text(self.output)
        self.set_action("确定并开始", "play")
        self.show_fraction(0)
        self.caption.show_text("保留内挂字幕，自动载入与原画视频同目录、同名的外挂字幕")
        try:
            if src and not self.batch:
                files = sidecars(src)
                self.caption.show_text(
                    "保留内挂字幕　·　"
                    + (
                        f"找到 {len(files)} 个同名外挂字幕文件"
                        if files
                        else "未找到同目录、同名的外挂字幕"
                    ),
                    "\n".join(p.name for p in files),
                )
            if not rec or not src:
                hint = (
                    "按文件名配对，扩展名可以不同" if self.batch else "录播中需要能听到原片的声音"
                )
                self.message("等待选择目录" if self.batch else "等待选择素材", hint)
                return
            selection = self.selection()
            pairs, issues = selection.pairs()
            if self.batch:
                existing = sum(selection.destination(a)[0].exists() for a, _ in pairs)
                total = len(pairs)
                text = f"匹配 {total} 组　待合成 {total - existing} 组"
                detail = f"已有 {existing} 组将跳过　配对异常 {len(issues)} 组"
                self.message(text, detail, "warn" if issues or not pairs else "")
                if issues:
                    self.detail.setToolTip("\n".join(issues[:40]))
            else:
                dest, number = selection.destination(src)
                self.message("准备就绪" if number == 1 else "已有同名成片，将另存为", dest.name)
        except (ValueError, OSError) as exc:
            self.message("请检查所选文件或目录", str(exc), "error")

    def message(self, status, detail, level=""):
        color = {"warn": "#92520d", "error": "#ac2d32", "ok": "#006f63"}.get(level, "#172f40")
        self.status.setStyleSheet(f"color: {color}")
        self.status.show_text(status)
        self.detail.show_text(detail)

    def show_fraction(self, fraction):
        self.bar.setValue(round(1000 * fraction))
        self.percent.setText(f"{self.bar.value() // 10}%")

    def set_action(self, text, glyph):
        stopping = glyph == "stop"
        self.action.setText(text)
        self.action.setObjectName("stop" if stopping else "primary")
        self.action.setIcon(icon(glyph, "#a63132" if stopping else "#ffffff"))
        self.action.setEnabled(True)
        refresh(self.action)

    def activate(self):
        if self.worker:
            self.request_stop()
            return
        if self.result_file:
            self.launch(self.result_file)
            return
        for idx, path in enumerate(self.paths[self.batch]):
            if not path:
                self.pick_source(idx)
                return
        selection = self.selection()
        try:
            selection.pairs()
        except (ValueError, OSError) as exc:
            self.message("请检查素材和输出目录", str(exc), "error")
            return
        self.worker = Worker(selection)
        self.worker.changed.connect(self.update_progress)
        self.worker.finished.connect(self.completed)
        self.set_busy(True)
        self.show_fraction(0)
        self.message("正在准备", "检查文件和输出目录")
        self.worker.start()

    def set_busy(self, busy):
        for control in (self.panel, self.segment, self.target):
            control.setEnabled(not busy)
        if busy:
            self.set_action("停止合成", "stop")
        else:
            self.set_action("确定并开始", "play")

    def update_progress(self, status, detail, fraction):
        if self.worker and not self.worker.cancellation.stopped.is_set():
            self.message(status, detail)
            self.show_fraction(fraction)

    def completed(self):
        worker, self.worker = self.worker, None
        result = worker.result
        worker.deleteLater()
        if self.exit_after_stop:
            self.close()
            return
        self.set_busy(False)
        self.message(result.status, result.detail, result.level)
        if result.level in ("ok", "warn"):
            self.show_fraction(1)
            self.result_file = result.file or self.output
            self.set_action(
                "播放成片" if result.file else "打开目录", "play" if result.file else "folder"
            )
        elif result.level == "error":
            self.set_action("重新开始", "play")
            msg = QMessageBox(
                QMessageBox.Icon.Warning, result.status, result.detail[:450], parent=self
            )
            msg.setTextFormat(Qt.TextFormat.PlainText)
            record = self.output / "合成记录.log"
            log = None
            if record.is_file():
                log = msg.addButton("查看记录", QMessageBox.ButtonRole.ActionRole)
            msg.addButton("关闭", QMessageBox.ButtonRole.RejectRole)
            msg.exec()
            if log is not None and msg.clickedButton() == log:
                self.launch(record)
        else:
            self.show_fraction(0)

    def request_stop(self, closing=False):
        if not self.worker or self.worker.cancellation.stopped.is_set():
            return
        reply = QMessageBox.question(
            self,
            "停止合成",
            "停止当前任务？已完成的成片会保留。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes and self.worker:
            self.exit_after_stop = closing
            self.worker.cancellation.cancel()
            self.action.setEnabled(False)
            self.message("正在停止", "正在清理本次任务的临时文件")

    def closeEvent(self, event):
        if self.worker:
            event.ignore()
            self.request_stop(closing=True)
        else:
            super().closeEvent(event)


def run():
    os.chdir(ROOT)
    os.environ["PATH"] = str(ROOT) + os.pathsep + os.environ.get("PATH", "")
    app = QApplication([])
    app.setApplicationName("Reaction 合成")
    app.setStyle("Fusion")
    window = Window()
    window.show()
    return app.exec()
