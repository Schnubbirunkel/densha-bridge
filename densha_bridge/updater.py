"""Neue Versionen auf GitHub finden, pruefen und an Ort und Stelle einspielen."""
import hashlib
import json
import os
import re
import ssl
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

from .util import FROZEN, VERSION, WINDOWS, clean_env

REPO = "Schnubbirunkel/densha-bridge"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
PAGE = f"https://github.com/{REPO}/releases/latest"
ASSET = "Densha_Bridge.exe" if WINDOWS else "Densha_Bridge.AppImage"


RESUME, PAD = "DENSHA_BRIDGE_RESUME", "DENSHA_BRIDGE_PAD"


class UpdateError(Exception):
    pass


def version_tuple(text):
    return tuple(int(n) for n in re.findall(r"\d+", text)[:3])


def own_file():
    """Die Datei, die ein Update ersetzt. None = aus dem Quelltext gestartet."""
    if not FROZEN:
        return None
    if WINDOWS:
        return Path(sys.executable)
    return Path(os.environ["APPIMAGE"]) if os.environ.get("APPIMAGE") else None


def _open(url, timeout):
    try:
        import certifi
        ctx = ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        ctx = ssl.create_default_context()
    req = urllib.request.Request(url, headers={"User-Agent": "densha-bridge-updater"})
    return urllib.request.urlopen(req, timeout=timeout, context=ctx)


def parse_release(data, current=VERSION):
    """-> {version, url, sha256} oder None, wenn nichts Neueres da ist."""
    version = data.get("tag_name", "").lstrip("v")
    if version_tuple(version) <= version_tuple(current):
        return None
    for a in data.get("assets", []):
        if a["name"] == ASSET:
            digest = a.get("digest") or ""
            return {"version": version, "url": a["browser_download_url"],
                    "sha256": digest.removeprefix("sha256:")}
    return None


def check():
    with _open(API, 15) as r:
        return parse_release(json.load(r))


def download(info, folder, progress):
    """Laedt in 'folder' und vergleicht die Pruefsumme. -> Pfad der neuen Datei"""
    if not info["sha256"]:
        raise UpdateError("no checksum")
    fd, name = tempfile.mkstemp(prefix=".densha-bridge-", dir=folder)
    sha, done = hashlib.sha256(), 0
    try:
        with os.fdopen(fd, "wb") as f, _open(info["url"], 60) as r:
            total = int(r.headers.get("Content-Length") or 0)
            while chunk := r.read(1 << 18):
                f.write(chunk)
                sha.update(chunk)
                done += len(chunk)
                if total:
                    progress(done * 100 // total)
        if sha.hexdigest() != info["sha256"]:
            raise UpdateError("checksum mismatch")
    except BaseException:
        os.unlink(name)
        raise
    return Path(name)


def cleanup():
    """Unter Windows bleibt die alte Datei liegen, bis das neue Programm laeuft."""
    target = own_file()
    if WINDOWS and target:
        try:
            target.with_suffix(".old").unlink(missing_ok=True)
        except OSError:
            pass


def install(info, progress, target=None):
    """Ersetzt die laufende Datei. Name und Ort bleiben, damit der Startmenue-Eintrag passt."""
    target = (target or own_file()).resolve()
    direct = os.access(target.parent, os.W_OK)
    new = download(info, target.parent if direct else None, progress)
    try:
        if WINDOWS:
            if not direct:
                raise UpdateError(f"{target.parent} is not writable")
            old = target.with_suffix(".old")
            old.unlink(missing_ok=True)
            target.rename(old)          # eine laufende .exe darf man umbenennen, nicht loeschen
            try:
                new.rename(target)
            except OSError:
                old.rename(target)
                raise
        elif direct:
            new.chmod(target.stat().st_mode & 0o777 | 0o100)
            new.replace(target)
        else:
            # z. B. vom Paket-Installer nach /opt gelegt: einmal nach dem Passwort fragen.
            # Erst daneben kopieren, dann umbenennen: die laufende Datei bleibt unberuehrt.
            script = 'install -m 755 "$1" "$2.new" && mv -f "$2.new" "$2"'
            code = subprocess.run(["pkexec", "sh", "-c", script, "sh", str(new), str(target)],
                                  env=clean_env()).returncode
            if code:
                raise UpdateError("not authorized")
    finally:
        new.unlink(missing_ok=True)
    return target


def restart(target, mode=None, pad_fd=None):
    """Startet die neue Version. Sie verbindet sich im selben Modus wieder und uebernimmt unter
    Linux das angemeldete Xbox-Pad, damit ein laufendes Spiel nichts davon merkt."""
    env = clean_env()
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    extra = {}
    if mode:
        env[RESUME] = mode
    if pad_fd is not None:
        env[PAD] = str(pad_fd)
        extra["pass_fds"] = [pad_fd]
    try:
        subprocess.Popen([str(target)], env=env, start_new_session=not WINDOWS, **extra)
    finally:
        if pad_fd is not None:
            os.close(pad_fd)


def handed_over():
    """-> (Modus, Dateideskriptor) vom Programm vor dem Neustart, jeweils oder None"""
    mode, fd = os.environ.pop(RESUME, None), os.environ.pop(PAD, "")
    return mode, int(fd) if fd.isdigit() else None
