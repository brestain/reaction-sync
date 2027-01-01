"""One output directory per Windows user, shared by both modes and the CLI."""

import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile


def settings_path():
    return (
        Path(os.environ.get("APPDATA") or Path.home() / ".config")
        / "ReactionSync"
        / "settings.json"
    )


def default_output():
    try:
        path = Path(json.loads(settings_path().read_text(encoding="utf8"))["output"])
        if path.is_absolute():
            return path
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return Path("OUTPUT")


def save_output(folder):
    target = settings_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=target.parent, delete=False, mode="w", encoding="utf8") as f:
        tmp = Path(f.name)
        json.dump({"output": str(Path(folder).absolute())}, f, ensure_ascii=False)
    try:
        tmp.replace(target)
    finally:
        tmp.unlink(missing_ok=True)
