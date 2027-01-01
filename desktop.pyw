"""Windowed entry point. Run via the adjacent Reaction 合成.exe."""

import ctypes
import sys
import traceback


def show_failure(exc_type, value, tb):
    detail = "".join(traceback.format_exception(exc_type, value, tb))[-1300:]
    if sys.platform == "win32":
        ctypes.windll.user32.MessageBoxW(None, detail, "Reaction 合成", 0x10)
    else:
        print(detail, file=sys.stderr)


if __name__ == "__main__":
    sys.excepthook = show_failure
    if sys.platform == "win32":
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ReactionSync.Desktop")
    from reactionsync.window import run

    sys.exit(run())
