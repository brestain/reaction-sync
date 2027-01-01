"""Build the small Windows launcher from source with the system .NET compiler."""

import os
import struct
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtWidgets import QApplication

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from reactionsync.appearance import icon


def make_icon(path):
    sizes = [16, 24, 32, 48, 64, 128, 256]
    brand = icon("brand")
    payload = bytearray()
    table = bytearray(struct.pack("<HHH", 0, 1, len(sizes)))
    for side in sizes:
        out = QBuffer()
        out.open(QIODevice.OpenModeFlag.WriteOnly)
        if not brand.pixmap(side, side).save(out, "PNG"):
            raise RuntimeError("Unable to export icon")
        data = bytes(out.data())
        offset = 6 + len(sizes) * 16 + len(payload)
        table.extend(
            struct.pack("<BBBBHHII", side % 256, side % 256, 0, 0, 1, 32, len(data), offset)
        )
        payload.extend(data)
    path.write_bytes(table + payload)


if __name__ == "__main__":
    app = QApplication([])
    csc = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    with TemporaryDirectory() as folder:
        path = Path(folder, "app.ico")
        make_icon(path)
        subprocess.run(
            [
                csc,
                "/nologo",
                "/target:winexe",
                "/codepage:65001",
                "/optimize+",
                "/reference:System.Windows.Forms.dll",
                "/win32icon:" + str(path),
                "/out:Reaction 合成.exe",
                ROOT / "launcher" / "Launcher.cs",
            ],
            cwd=ROOT,
            check=True,
        )
