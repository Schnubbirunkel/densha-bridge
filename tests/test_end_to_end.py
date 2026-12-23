"""Von der Einrichtung bis zum Xbox-Pad, mit einem nachgebildeten Adapter mit zwei Buchsen."""
import os
import sys
import time
import traceback

import pytest

if sys.platform == "win32":
    pytest.skip("Linux only", allow_module_level=True)

import evdev
from evdev import ecodes as e
from PyQt6.QtWidgets import QApplication, QMessageBox

from densha_bridge import engine, gui, linux, util
from densha_bridge.core import BRAKE_BITS, BUTTONS, POWER_BITS

FIRST = e.BTN_JOYSTICK
BRAKE = {1: FIRST, 2: FIRST + 1, 4: FIRST + 2, 8: FIRST + 3}
POWER = [FIRST + 4, FIRST + 5, FIRST + 6]
KEYS = {n: FIRST + 7 + i for i, n in enumerate(BUTTONS)}


class Adapter:
    def __init__(self):
        self.ports = [evdev.UInput({e.EV_KEY: list(range(FIRST, FIRST + 12))}, vendor=0x0810,
                                   product=1, name="Twin USB Joystick", phys="usb-test/input0")
                      for _ in range(2)]
        self.down = set()
        self.set(0, 0)

    def set(self, brake, power, *buttons):
        want = {k for b, k in BRAKE.items() if BRAKE_BITS[brake] & b}
        want |= {k for k, on in zip(POWER, POWER_BITS[power]) if on}
        want |= {KEYS[b] for b in buttons}
        for k in want ^ self.down:
            self.ports[1].write(e.EV_KEY, k, int(k in want))
        self.ports[1].syn()
        self.down = want


@pytest.fixture
def rig(tmp_path, monkeypatch):
    if not os.access("/dev/uinput", os.W_OK):
        if os.environ.get("REQUIRE_DEVICES"):
            pytest.fail("/dev/uinput missing")
        pytest.skip("/dev/uinput missing")
    monkeypatch.setattr(util, "CONFIG", tmp_path / "densha-bridge.json")
    monkeypatch.setattr(QMessageBox, "information", lambda *a: None)

    # Eine Ausnahme in einem Qt-Slot beendet den Prozess, deshalb sammeln und in until() pruefen
    problems = []
    monkeypatch.setattr(QMessageBox, "warning", lambda _, title, text: problems.append(text))
    monkeypatch.setattr(sys, "excepthook",
                        lambda *exc: problems.append("".join(traceback.format_exception(*exc))))
    monkeypatch.setattr(engine, "LOG", tmp_path / "error.log")
    app = QApplication.instance() or QApplication(sys.argv)
    adapter = Adapter()
    time.sleep(1)
    win = gui.Window(check_updates=False)
    win.show()

    def until(what, timeout=8):
        end = time.monotonic() + timeout
        while not what():
            assert win.engine.is_alive(), "engine thread died"
            assert not problems, "\n".join(problems) + (
                engine.LOG.read_text() if engine.LOG.exists() else "")
            assert time.monotonic() < end, win.wizard.status.text() + win.home.status.text()
            app.processEvents()
            time.sleep(0.01)
    yield win, adapter, until
    win.close()
    for p in adapter.ports:
        p.close()


def test_setup_then_play(rig):
    win, adapter, until = rig
    wiz = win.wizard
    win.start_wizard()
    for _ in range(20):                 # "ein paar Mal A druecken"
        adapter.set(0, 0, "A")
        time.sleep(0.05)
        adapter.set(0, 0)
        until(lambda t=time.monotonic(): time.monotonic() - t > 0.1)
        if wiz.pos:
            break
    assert wiz.pos == 1, "button A was not detected"
    assert win.engine.device["index"] == 1
    while win.currentWidget() is wiz:
        kind, n = wiz.steps[wiz.pos]
        pos = wiz.pos
        if kind == "button":
            adapter.set(0, 0, n)
            until(lambda: wiz.pos > pos or win.currentWidget() is not wiz)
            adapter.set(0, 0)
            until(lambda: win.currentWidget() is not wiz or not wiz.wait_release)
        else:
            adapter.set(n if kind == "brake" else 0, n if kind == "power" else 0)
            until(lambda: wiz.next.isEnabled() and wiz.engine.raw_since + 0.3 < time.monotonic())
            wiz.next.click()
            assert wiz.pos == pos + 1

    win.home.radios["xbox"].setChecked(True)
    until(lambda: win.home.toggle.isEnabled() and win.engine.dec and win.engine.dec.notch == 0)
    win.home.toggle.click()
    until(lambda: win.engine.mode == "xbox")
    time.sleep(0.5)
    pad = evdev.InputDevice(win.engine.out.pad.ui.device.path)
    for name, code in (("A", e.BTN_SOUTH), ("B", e.BTN_EAST), ("START", e.BTN_START)):
        adapter.set(0, 0, name)
        until(lambda: code in pad.active_keys())
        adapter.set(0, 0)
        until(lambda: code not in pad.active_keys())
    adapter.set(0, 0, "SELECT")
    adapter.set(0, 0, "SELECT", "B")
    until(lambda: pad.absinfo(e.ABS_HAT0Y).value == 1)
    adapter.set(0, 0)
    until(lambda: pad.absinfo(e.ABS_HAT0Y).value == 0)

    pulls = []

    def collect():              # laufend lesen, der Puffer des Kernels fasst nur wenige Schritte
        while (ev := pad.read_one()) is not None:
            if ev.type == e.EV_ABS and ev.value == 255:
                pulls.append(ev)

    collect()
    adapter.set(0, 4)
    until(lambda: collect() or win.engine.out.current == 4 and win.engine.out.held is None)
    collect()
    assert [ev.code for ev in pulls] == [e.ABS_RZ] * 12
    adapter.set(9, 0)
    until(lambda: e.BTN_NORTH in pad.active_keys())
    assert not any(d.ident[0] == 0x045E for d in linux.gamepads())

    # Profil Meitetsu: Wechsel trennt, danach Schritte mit A und Y, Neutral mit X
    pad.close()
    win.home.games.setCurrentIndex(win.home.games.findData("meitetsu"))
    until(lambda: win.engine.mode is None)
    adapter.set(8, 0)
    until(lambda: win.home.toggle.isEnabled() and win.engine.dec and win.engine.dec.notch == -8)
    win.home.toggle.click()
    until(lambda: win.engine.mode == "meitetsu")
    time.sleep(0.5)
    pad = evdev.InputDevice(win.engine.out.pad.ui.device.path)
    presses = []

    def pressed():
        while (ev := pad.read_one()) is not None:
            if ev.type == e.EV_KEY and ev.value == 1:
                presses.append(ev.code)
        return presses
    adapter.set(0, 3)
    until(lambda: len(pressed()) == 4 and win.engine.out.held is None)
    assert presses == [e.BTN_NORTH] + [e.BTN_SOUTH] * 3
    adapter.set(2, 0)
    until(lambda: len(pressed()) == 7 and win.engine.out.held is None)
    assert presses[4:] == [e.BTN_NORTH] + [e.BTN_WEST] * 2
    pad.close()
    win.home.games.setCurrentIndex(win.home.games.findData("retro"))
    until(lambda: win.engine.mode is None)

    # Profil Kyoto: erst mit Tasten, dann ist jeder Hebel ein Stick
    win.home.games.setCurrentIndex(win.home.games.findData("kyoto"))
    adapter.set(0, 0)
    until(lambda: win.home.toggle.isEnabled() and win.engine.dec and win.engine.dec.notch == 0)
    win.home.toggle.click()
    until(lambda: win.engine.mode == "kyoto")
    time.sleep(0.5)
    pad = evdev.InputDevice(win.engine.out.pad.ui.device.path)
    presses.clear()
    adapter.set(0, 2)
    until(lambda: len(pressed()) == 4 and win.engine.out.held is None)
    assert presses == [e.KEY_UP, e.KEY_S, e.KEY_X, e.KEY_X]
    pad.close()
    win.home.toggle.click()
    until(lambda: win.engine.mode is None and not win.home.toggle.objectName() == "stop")
    win.home.kyoto_via.setCurrentIndex(win.home.kyoto_via.findData("stick"))
    adapter.set(0, 0)
    until(lambda: win.home.toggle.isEnabled() and win.engine.dec and win.engine.dec.notch == 0)
    win.home.toggle.click()
    until(lambda: win.engine.mode == "kyoto")
    time.sleep(0.5)
    pad = evdev.InputDevice(win.engine.out.pad.ui.device.path)
    axis = lambda code: pad.absinfo(code).value
    adapter.set(5, 2)
    until(lambda: win.engine.out.power.pos == 2 and win.engine.out.brake.pos == 5)
    assert axis(e.ABS_X) > 30000 and 5000 < axis(e.ABS_Y) < 12000       # rechts, etwas unten
    assert axis(e.ABS_RY) > 30000 and 2000 < axis(e.ABS_RX) < 7000      # unten
    adapter.set(0, 0)
    until(lambda: win.engine.dec.notch == 0 and win.engine.out.power.pos is None
          and win.engine.out.brake.pos is None)
    assert not any(map(axis, (e.ABS_X, e.ABS_Y, e.ABS_RX, e.ABS_RY)))
    pad.close()
    win.home.games.setCurrentIndex(win.home.games.findData("retro"))
    until(lambda: win.engine.mode is None)

    # Profil JR EAST mit zwei Hebeln: jeder Hebel hat eigene Tasten
    win.home.games.setCurrentIndex(win.home.games.findData("jreast"))
    win.home.jr_levers.setCurrentIndex(win.home.jr_levers.findData(2))
    win.home.jr_layout.setCurrentIndex(win.home.jr_layout.findData("qwertz"))
    adapter.set(0, 0)
    until(lambda: win.home.toggle.isEnabled() and win.engine.dec and win.engine.dec.notch == 0)
    win.home.toggle.click()
    until(lambda: win.engine.mode == "jreast")
    time.sleep(0.5)
    pad = evdev.InputDevice(win.engine.out.pad.ui.device.path)
    presses.clear()
    adapter.set(2, 0)
    until(lambda: len(pressed()) == 4 and win.engine.out.held is None)
    assert presses == [e.KEY_M, e.KEY_DOT, e.KEY_DOT, e.KEY_S]
    adapter.set(2, 1)       # Fahren bei angelegter Bremse
    until(lambda: len(pressed()) == 5 and win.engine.out.held is None)
    assert presses[4:] == [e.KEY_Y]
    adapter.set(2, 1, "A")
    until(lambda: e.KEY_ENTER in pad.active_keys())
    adapter.set(0, 0)
    pad.close()
    win.home.games.setCurrentIndex(win.home.games.findData("retro"))
    until(lambda: win.engine.mode is None)

    # dasselbe als ZUIKI-Mascon
    if not os.access("/dev/uhid", os.W_OK):
        return
    adapter.set(3, 0)
    win.home.radios["zuiki"].setChecked(True)
    until(lambda: win.home.toggle.isEnabled() and win.engine.dec and win.engine.dec.notch == -3)
    win.home.toggle.click()

    def mascon():
        found = [d for d in map(evdev.InputDevice, evdev.list_devices()) if d.info.vendor == 0x0F0D]
        return found and found[0]
    until(mascon)
    dev = mascon()
    until(lambda: dev.absinfo(e.ABS_Y).value == linux.ZUIKI_Y[-3])
    adapter.set(0, 5, "A")
    until(lambda: dev.absinfo(e.ABS_Y).value == 0xFF and 306 in dev.active_keys())
