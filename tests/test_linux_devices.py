"""Echte Kernel-Geraete. Laeuft in der CI mit geladenen Modulen, sonst uebersprungen."""
import glob
import os
import sys
import time
from pathlib import Path

import pytest

if sys.platform == "win32":
    pytest.skip("Linux only", allow_module_level=True)

import evdev
from evdev import ecodes as e

from densha_bridge import linux, updater


def need(path):
    if not os.access(path, os.W_OK):
        if os.environ.get("REQUIRE_DEVICES"):
            pytest.fail(f"{path} missing")
        pytest.skip(f"{path} missing")


def test_descriptor_is_well_formed():
    d, pos, bits, depth = linux.ZuikiOut.DESCRIPTOR, 0, 0, 0
    size = count = 0
    while pos < len(d):
        n = (0, 1, 2, 4)[d[pos] & 3]
        tag, val = d[pos] & 0xFC, int.from_bytes(d[pos + 1:pos + 1 + n], "little")
        size, count = val if tag == 0x74 else size, val if tag == 0x94 else count
        bits += size * count if tag == 0x80 else 0
        depth += (tag == 0xA0) - (tag == 0xC0)
        pos += 1 + n
    assert pos == len(d) and depth == 0 and bits == 64


def test_zuiki_is_a_hid_device_with_hidraw_node():
    need("/dev/uhid")
    out = linux.ZuikiOut(-8)
    try:
        end, node = time.monotonic() + 5, None
        while node is None and time.monotonic() < end:
            out.tick(time.monotonic())
            for u in glob.glob("/sys/class/hidraw/*/device/uevent"):
                if "0003:00000F0D:000000C1" in open(u).read():
                    node = "/dev/" + u.split("/")[4]
            time.sleep(0.02)
        assert node, "no hidraw node"
        time.sleep(0.5)
        out.notch(5, 0)
        out.button("A", True)
        out.dpad("y", 1)
        with open(node, "rb", buffering=0) as f:
            out.tick(time.monotonic() + 1)      # hidraw liefert nur, was nach dem Oeffnen kommt
            assert f.read(8) == bytes([4, 0, 4, 0x80, 0xFF, 0x80, 0x80, 0])
        pads = [evdev.InputDevice(p) for p in evdev.list_devices()]
        pad = next(p for p in pads if p.info.vendor == 0x0F0D)
        assert pad.absinfo(e.ABS_Y).value == 0xFF and 306 in pad.active_keys()
        assert not any(d.ident[0] == 0x0F0D for d in linux.gamepads())
    finally:
        out.close()


def test_xbox_pad_survives_a_restart_of_the_program(monkeypatch, tmp_path):
    """Nach einem Update uebernimmt der neue Prozess dasselbe Geraet."""
    need("/dev/uinput")
    pad = linux.XboxPad()
    time.sleep(0.5)
    dev = evdev.InputDevice(pad.ui.device.path)
    code = f"""#!{sys.executable}
import sys, time
sys.path.insert(0, {str(Path(__file__).resolve().parent.parent)!r})
from densha_bridge import linux, updater
mode, fd = updater.handed_over()
assert mode == "meitetsu"
pad = linux.inherit_xbox(fd)
pad.set("A", True)
time.sleep(2)
pad.close()
"""
    program = tmp_path / "new-version"
    program.write_text(code)
    program.chmod(0o755)
    updater.restart(program, "meitetsu", pad.handover())
    end = time.monotonic() + 10
    while e.BTN_SOUTH not in dev.active_keys():
        assert time.monotonic() < end, "new process did not press A"
        time.sleep(0.02)
    with pytest.raises(OSError):            # der neue Prozess meldet es am Ende ab
        while time.monotonic() < end:
            dev.active_keys()
            time.sleep(0.05)
    dev.close()


def test_inherit_refuses_other_files(tmp_path):
    need("/dev/uinput")
    with open(tmp_path / "x", "w") as f:
        assert linux.inherit_xbox(f.fileno()) is None
    assert linux.inherit_xbox(9999) is None


def test_xbox_pad_moves_the_stick():
    need("/dev/uinput")
    pad = linux.XboxPad()
    try:
        time.sleep(0.5)
        dev = evdev.InputDevice(pad.ui.device.path)
        for name, (code, value) in pad.AXES.items():
            pad.set(name, True)
            assert dev.absinfo(code).value == value
            pad.set(name, False)
            assert dev.absinfo(code).value == 0
    finally:
        pad.close()
