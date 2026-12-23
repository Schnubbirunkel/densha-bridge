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


def test_each_game_has_its_own_profile(window, monkeypatch):
    win, app, path = window
    home, opened = win.home, []
    monkeypatch.setattr(win, "open_url", opened.append)
    home.radios[gui.backend.DEFAULT_MODE].setChecked(True)
    home.game.setEnabled(True)
    home.game.click()
    home.games.setCurrentIndex(home.games.findData("meitetsu"))
    assert home.mode() == "meitetsu" and not home.xbox_box.isVisible()
    assert not any(r.isVisible() for r in home.radios.values())
    assert "MEITETSU" in home.game.text()
    home.game.click()
    assert opened == ["steam://rungameid/2951440", "steam://rungameid/2281540"]
    saved = json.loads(path.read_text())
    assert saved["game"] == "meitetsu" and saved["mode"] == gui.backend.DEFAULT_MODE
    win.rebuild()                               # wie nach einem Neustart
    assert win.home.mode() == "meitetsu"
    assert win.home.smooth.isChecked() and win.engine.smooth
    win.home.games.setCurrentIndex(0)
    assert win.home.mode() == gui.backend.DEFAULT_MODE
    assert not win.home.smooth.isChecked() and not win.engine.smooth
    win.home.smooth.setChecked(True)            # Haken gilt sofort und nur fuer dieses Profil
    assert win.engine.smooth
    win.home.games.setCurrentIndex(1)
    win.home.smooth.setChecked(False)
    assert json.loads(path.read_text())["smooth"] == {"retro": True, "meitetsu": False,
                                                         "jreast": True, "kyoto": True}


def test_jreast_profile_joins_an_existing_config(tmp_path, monkeypatch):
    path = tmp_path / "densha-bridge.json"
    path.write_text(json.dumps({"game": "meitetsu", "smooth": {"retro": True, "meitetsu": False}}))
    monkeypatch.setattr(util, "CONFIG", path)
    monkeypatch.setattr(gui.QLocale, "system", lambda: gui.QLocale("de_DE"))
    app = QApplication.instance() or QApplication(sys.argv)
    win = gui.Window(check_updates=False)
    win.show()
    app.processEvents()
    home = win.home
    assert not home.smooth.isChecked() and not home.jr_box.isVisible()
    home.games.setCurrentIndex(home.games.findData("jreast"))
    assert home.mode() == "jreast" and home.jr_box.isVisible() and home.smooth.isChecked()
    home.jr_levers.setCurrentIndex(1)
    win.close()
    saved = json.loads(path.read_text())
    assert saved["jreast"] == {"levers": 2, "brakes": 8, "layout": "qwertz"}
    assert saved["smooth"] == {"retro": True, "meitetsu": False, "jreast": True, "kyoto": True}


def test_restart_after_update_warns_only_while_connected(window, monkeypatch):
    win, app, _ = window
    calls, texts = [], []
    monkeypatch.setattr(updater, "restart", calls.append)
    win.installed = "file"

    def answer(name):
        def click():
            box = app.activeModalWidget()
            texts.append(box.text())
            next(b for b in box.buttons() if b.text() == name).click()
        gui.QTimer.singleShot(0, click)
    win.engine.mode = "meitetsu"
    answer("Später")
    win.do_update()
    assert not calls and win.isVisible() and "speichern" in texts[0]
    answer("Jetzt neu starten")
    win.do_update()
    assert calls == ["file"] and len(texts) == 2


def test_restart_without_connection_does_not_ask(window, monkeypatch):
    win, _, _ = window
    calls = []
    monkeypatch.setattr(updater, "restart", calls.append)
    monkeypatch.setattr(win, "confirm_restart", lambda: 1 / 0)
    win.installed = "file"
    win.do_update()
    assert calls == ["file"]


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


def test_every_button_can_be_clicked(window, monkeypatch):
    """Eine Ausnahme in einem Knopf beendet sonst das ganze Programm."""
    win, app, _ = window
    errors, shown = [], []
    monkeypatch.setattr(sys, "excepthook", lambda *exc: errors.append(exc))
    for name in ("information", "warning"):
        monkeypatch.setattr(gui.QMessageBox, name, lambda *a: shown.append(a[2]))
    monkeypatch.setattr(gui.backend, "fix_permission", lambda: False)
    monkeypatch.setattr(gui.subprocess, "Popen", lambda *a, **k: shown.append(a[0]))
    monkeypatch.setattr(gui.os, "startfile", shown.append, raising=False)
    monkeypatch.setattr(updater, "check", lambda: None)
    for lang in ("de", "en"):
        win.change_lang(lang)
        app.processEvents()
        win.on_update_found({"version": "9.0.0", "url": "", "sha256": ""}, True)
        for mode in win.home.radios.values():
            mode.setChecked(True)
            for combo in win.home.findChildren(gui.QComboBox):
                if combo.count() != 2:          # nicht die Sprache
                    combo.setCurrentIndex(1)
            for b in win.home.findChildren(gui.QPushButton):
                b.setEnabled(True)
                b.click()
                win.poll()
                app.processEvents()
                win.wizard_cancel()
    if gui.backend.STEAM_OPTION:
        assert QApplication.clipboard().text() == gui.backend.STEAM_OPTION
        assert win.home.copy.text() in ("Copied", "Copy launch option")
    assert not errors and shown


def test_crash_in_the_window_is_reported(window, monkeypatch, tmp_path):
    from densha_bridge import engine
    win, app, _ = window
    monkeypatch.setattr(engine, "LOG", tmp_path / "error.log")
    monkeypatch.setattr(sys, "excepthook", gui.report_crash)
    shown = []
    monkeypatch.setattr(gui.QMessageBox, "warning", lambda *a: shown.append(a[2]))
    gui.QTimer.singleShot(0, lambda: 1 / 0)
    app.processEvents()
    win.poll()
    assert "error.log" in shown[0] and "ZeroDivisionError" in (tmp_path / "error.log").read_text()
