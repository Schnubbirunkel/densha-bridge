import sys

import pytest

if sys.platform != "win32":
    pytest.skip("Windows only", allow_module_level=True)

import ctypes

from densha_bridge import windows
from densha_bridge.core import BridgeError, JrEastOut, KyotoOut
from densha_bridge.gui import Home


def test_structures_and_pov():
    assert ctypes.sizeof(windows.JOYINFOEX) == 52
    assert ctypes.sizeof(windows.JOYCAPSW) == 728
    assert ctypes.sizeof(windows.INPUT) == 40
    caps = windows.JOYCAPSW(wNumAxes=2, wXmax=65535, wYmax=65535)
    for pov, want in ((65535, (0, 0)), (0, (0, -1)), (9000, (1, 0)), (18000, (0, 1)),
                      (27000, (-1, 0)), (31500, (-1, -1))):
        s = windows.decode(windows.JOYINFOEX(dwPOV=pov, dwXpos=32767, dwYpos=0, dwButtons=5), caps)
        assert (s["A16"], s["A17"]) == want
        assert s["A0"] == 0 and s["A1"] == -1 and s["K1"] and s["K3"] and "K2" not in s


def test_every_key_has_a_scancode():
    assert all(k in windows.SCAN or k in windows.EXTENDED for k in {*Home.KEYS, *JrEastOut.names(), *KyotoOut.names()} if k)


def test_keyboard_reaches_windows():
    pad = windows.KeyPad()
    pad.set("LEFTSHIFT", True)
    pad.close()
    assert not pad.held


def test_gamepads_and_missing_driver():
    windows.gamepads()
    try:
        windows.XboxPad().close()
    except BridgeError as err:
        assert "ViGEmBus" in str(err)
