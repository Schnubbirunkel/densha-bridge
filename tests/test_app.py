"""Oberflaeche und Updater ohne Controller."""
import hashlib
import json
import sys

import pytest
from PyQt6.QtWidgets import QApplication

from densha_bridge import gui, updater, util


@pytest.fixture
def window(tmp_path, monkeypatch):
    path = tmp_path / "densha-bridge.json"
    # so sieht die Datei der alten Einzeldatei-Fassung aus
    path.write_text(json.dumps({"mode": "xbox", "bottom": -8, "lang": "de", "calibration": {
        "brake": {"1": "K1", "2": "K2", "4": "K3", "8": "K4"}, "buttons": {},
        "power": {"kind": "buttons", "tri": "K5", "left": "K6", "right": "K7"}},
        "keys": {"hoch": "KEY_W", "runter": "KEY_S", "notbremse": None, "A": "KEY_H"}}))
    monkeypatch.setattr(util, "CONFIG", path)
    app = QApplication.instance() or QApplication(sys.argv)
    win = gui.Window(check_updates=False)
    win.show()
    app.processEvents()
    yield win, app, path
    win.close()


def test_old_config_is_kept_and_language_switches(window):
    win, app, path = window
    assert win.cfg["calibration"]["power"]["tri"] == "K5"
    assert win.home.mode() == "xbox" and win.home.lever.currentData() == "trigger"
    assert win.home.eb.currentData() == "X"
    assert win.cfg["keys"]["hoch"] == "W" and win.cfg["keys"]["notbremse"] == ""
    win.poll()
    assert win.home.setup.text() == "Neu einrichten"
    win.change_lang("en")
    app.processEvents()
    win.poll()
    assert win.home.setup.text() == "Set up again"
    assert json.loads(path.read_text())["lang"] == "en"
    win.start_wizard()
    win.poll()
    assert win.wizard.next.text() == "Next"


def test_update_bar(window):
    win, app, _ = window
    win.on_update_found({"version": "9.0.0", "url": "", "sha256": ""}, False)
    assert win.home.update_bar.isVisible() and "9.0.0" in win.home.update_text.text()


def test_install_replaces_file_and_checks_hash(tmp_path):
    source, target = tmp_path / "new.bin", tmp_path / "app" / "Densha_Bridge.bin"
    target.parent.mkdir()
    source.write_bytes(b"new" * 100000)
    target.write_bytes(b"old")
    target.chmod(0o755)
    info = {"version": "9", "url": source.as_uri(), "sha256": "0" * 64}
    with pytest.raises(updater.UpdateError):
        updater.install(info, lambda p: None, target)
    assert target.read_bytes() == b"old" and len(list(target.parent.iterdir())) == 1
    info["sha256"] = hashlib.sha256(source.read_bytes()).hexdigest()
    seen = []
    assert updater.install(info, seen.append, target) == target.resolve()
    assert target.read_bytes() == source.read_bytes() and seen[-1] == 100
