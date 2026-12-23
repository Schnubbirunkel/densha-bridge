"""Echte Kernel-Geraete. Laeuft in der CI mit geladenen Modulen, sonst uebersprungen."""
import glob
import os
import sys
import time

import pytest

if sys.platform == "win32":
    pytest.skip("Linux only", allow_module_level=True)

import evdev
from evdev import ecodes as e

from densha_bridge import linux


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
            assert f.read(8) == bytes([1, 0, 4, 0x80, 0xFF, 0x80, 0x80, 0])
        pads = [evdev.InputDevice(p) for p in evdev.list_devices()]
        pad = next(p for p in pads if p.info.vendor == 0x0F0D)
        assert pad.absinfo(e.ABS_Y).value == 0xFF and 304 in pad.active_keys()
        assert not any(d.ident[0] == 0x0F0D for d in linux.gamepads())
    finally:
        out.close()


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
