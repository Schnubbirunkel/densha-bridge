"""Pfade, Einstellungen und Umgebung."""
import json
import os
import sys
from pathlib import Path

WINDOWS = sys.platform == "win32"
FROZEN = getattr(sys, "frozen", False)
_ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
VERSION = (_ROOT / "VERSION").read_text().strip()
ICON = _ROOT / "packaging" / "densha-bridge.png"

if WINDOWS:
    _DIR = Path(os.environ.get("APPDATA", Path.home())) / "Densha Bridge"
else:
    _DIR = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
CONFIG = _DIR / "densha-bridge.json"


def load_config():
    try:
        cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    # Fruehere Fassungen haben "KEY_W" statt "W" gespeichert.
    if isinstance(cfg.get("keys"), dict):
        cfg["keys"] = {k: (v or "").removeprefix("KEY_") for k, v in cfg["keys"].items()}
    return cfg


def save_config(cfg):
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    tmp.replace(CONFIG)


def clean_env():
    """Umgebung fuer fremde Programme: ohne die Pfade, die AppImage und PyInstaller setzen."""
    env = dict(os.environ)
    if FROZEN and not WINDOWS:
        orig = env.pop("LD_LIBRARY_PATH_ORIG", None)
        env.pop("LD_LIBRARY_PATH", None)
        if orig:
            env["LD_LIBRARY_PATH"] = orig
    for k in ("APPIMAGE", "APPDIR", "ARGV0", "OWD", "QT_PLUGIN_PATH", "QML2_IMPORT_PATH"):
        env.pop(k, None)
    return env
