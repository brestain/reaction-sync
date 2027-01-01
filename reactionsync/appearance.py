"""Desktop palette and resolution-independent control artwork."""

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QLabel

ICON_PATHS = {
    "sound": '<path d="M2 11v2m4-6v10M10 3v18m4-13v8m4-11v14m4-9v4"/>',
    "film": '<rect x="2" y="4" width="20" height="16" rx="3"/>'
    '<path d="M2.5 8h19M7 4.5 5 8m8-3.5L11 8m8-3.5L17 8"/>'
    '<path d="M10.5 11.5 15 14l-4.5 2.5z" fill="currentColor" stroke-width="1"/>',
    "folder": '<path d="M3 19V5a1 1 0 0 1 1-1h5l2 2h9a1 1 0 0 1 1 1v2M3 19l2-8a1 1 0 0 1 1-1h15a1 1 0 0 1 1 1.3l-2 7A2 2 0 0 1 18 20H4a1 1 0 0 1-1-1Z"/>',
    "caption": '<rect x="1.5" y="4" width="21" height="16" rx="3"/><path d="M10 10a2.5 2.5 0 1 0 0 4m8-4a2.5 2.5 0 1 0 0 4"/>',
    "play": '<path fill="currentColor" d="M6 4.6a.8.8 0 0 1 1.2-.7l12 7.4a.8.8 0 0 1 0 1.4l-12 7.4a.8.8 0 0 1-1.2-.7Z"/>',
    "stop": '<rect x="5" y="5" width="14" height="14" rx="2" fill="currentColor"/>',
    "open": '<path d="M10 5H5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-5M14 3h7v7M21 3 10 14"/>',
    "file": '<path d="M13 2.5H6A1.5 1.5 0 0 0 4.5 4v16A1.5 1.5 0 0 0 6 21.5h12a1.5 1.5 0 0 0 1.5-1.5V9zM13 3v6h6M8 13h7m-7 4h5"/>',
    "batch": '<rect x="6" y="6" width="15" height="15" rx="2"/><path d="M2.5 16V5A2.5 2.5 0 0 1 5 2.5h11M10 11h7m-7 5h7"/>',
    "brand": '<rect width="24" height="24" rx="6.5" fill="#00786d" stroke="none"/>'
    '<path d="M4.5 11v2m3-5v8m3-11v14" stroke="white" stroke-width="1.8"/>'
    '<path d="M14 7.7 20 12l-6 4.3z" fill="#acffdc" stroke="#acffdc" stroke-width="1.3"/>',
}


def icon(name, color="#435667"):
    body = ICON_PATHS[name].replace("currentColor", color)
    svg = QSvgRenderer(
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" '
            f'stroke="{color}" stroke-width="1.8" fill="none" stroke-linejoin="round" '
            f'stroke-linecap="round">{body}</svg>'
        ).encode()
    )
    result = QIcon()
    for side in (
        (16, 20, 24, 32, 40, 48, 64, 96, 128, 256) if name == "brand" else (16, 24, 32, 48, 64)
    ):
        image = QPixmap(side, side)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        svg.render(painter)
        painter.end()
        result.addPixmap(image)
    return result


def symbol(name, size, color="#435667"):
    label = QLabel()
    label.setFixedSize(size, size)
    label.setPixmap(icon(name, color).pixmap(QSize(size, size), label.devicePixelRatioF()))
    return label


STYLE = """
QWidget { color: #172f40; font: 14px "Microsoft YaHei UI"; }
QWidget#window { background: #f3f7f8; }
QLabel { background: transparent; border: none; }
QLabel#title { font-size: 24px; font-weight: 700; }
QLabel#role { font-size: 16px; font-weight: 600; }
QLabel#small { font-size: 13px; color: #536978; }
QLabel#file { font-size: 14px; color: #283f50; }
QLabel#status { font-weight: 600; font-size: 15px; }
QLabel#percent { color: #006f64; font: 600 15px "Segoe UI"; }
QFrame#segment { background: #e1eaed; border-radius: 9px; }
QFrame#sources, QFrame#output { background: white; border: 1px solid #d4dfe4; border-radius: 13px; }
QFrame#output { border-radius: 9px; }
QFrame#footer { background: white; border-top: 1px solid #d6e0e4; }
QFrame#hairline { background: #e2e9ec; max-height: 1px; min-height: 1px; }
QFrame#source { background: transparent; border: 1px solid transparent; border-radius: 10px; }
QFrame#source:hover { background: #f6fafb; }
QFrame#source[drop="true"] { background: #e2f6f1; border: 1px dashed #00786d; }
QPushButton { color: #273f4f; background: white; border: 1px solid #c4d2d9;
    padding: 0 15px; height: 34px; border-radius: 7px; }
QPushButton:hover { color: #006d62; background: #f2faf8; border-color: #64aa9e; }
QPushButton:pressed { background: #d8f1ec; }
QPushButton:disabled { color: #788c99; border-color: #dee6ea; background: #f8fafb; }
QPushButton#mode { color: #465f6f; background: transparent; border-color: transparent;
    padding: 0 13px; border-radius: 6px; height: 30px; }
QPushButton#mode:hover { background: #edf3f5; }
QPushButton#mode:checked { color: #006b60; background: white; font-weight: 600; }
QPushButton#mode:disabled { color: #687f8e; }
QPushButton#link { font-size: 13px; height: 26px; padding: 0 4px; color: #006e63;
    background: transparent; border: 1px solid transparent; }
QPushButton#link:hover { background: #e1efed; }
QPushButton#change { border-color: transparent; background: #edf3f5; height: 30px; }
QPushButton#change:hover { color: #006e63; background: #e1efed; }
QPushButton#primary, QPushButton#stop { font-size: 15px; font-weight: 600;
    color: white; background: #00786d; border: 2px solid transparent; border-radius: 9px; }
QPushButton#primary:hover { background: #00675d; }
QPushButton#primary:pressed { background: #00574f; }
QPushButton#stop { background: #fff; color: #a63132; border: 1px solid #e4b8b6; }
QPushButton#stop:hover { background: #fff4f2; }
QPushButton#stop:disabled { color: #756466; background: #f6f4f4; border-color: #ded6d6; }
QPushButton:focus, QPushButton#mode:focus, QPushButton#link:focus, QPushButton#change:focus,
QPushButton#primary:focus, QPushButton#stop:focus { border-color: #2873d4; }
QProgressBar { background: #e4ecef; border: 0; border-radius: 4px; }
QProgressBar::chunk { background: #008577; border-radius: 4px; }
QToolTip { background: #183343; color: white; padding: 5px; border: 0; }
"""
