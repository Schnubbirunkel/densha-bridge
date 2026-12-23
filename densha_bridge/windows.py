"""Windows: Adapter ueber winmm lesen, Tastatur ueber SendInput, Xbox-Pad ueber ViGEmBus."""
import ctypes
import sys
import time
from ctypes import wintypes as w
from pathlib import Path

from .core import BridgeError
from .i18n import T

MODES = ("tastatur", "xbox")
DEFAULT_MODE = "tastatur"
STEAM_OPTION = ""
VIGEM_URL = "https://github.com/nefarius/ViGEmBus/releases/latest"

winmm = ctypes.WinDLL("winmm")
user32 = ctypes.WinDLL("user32", use_last_error=True)


class JOYCAPSW(ctypes.Structure):
    _fields_ = [("wMid", w.WORD), ("wPid", w.WORD), ("szPname", w.WCHAR * 32),
                *[(n, w.UINT) for n in (
                    "wXmin", "wXmax", "wYmin", "wYmax", "wZmin", "wZmax", "wNumButtons",
                    "wPeriodMin", "wPeriodMax", "wRmin", "wRmax", "wUmin", "wUmax", "wVmin",
                    "wVmax", "wCaps", "wMaxAxes", "wNumAxes", "wMaxButtons")],
                ("szRegKey", w.WCHAR * 32), ("szOEMVxD", w.WCHAR * 260)]


class JOYINFOEX(ctypes.Structure):
    _fields_ = [(n, w.DWORD) for n in (
        "dwSize", "dwFlags", "dwXpos", "dwYpos", "dwZpos", "dwRpos", "dwUpos", "dwVpos",
        "dwButtons", "dwButtonNumber", "dwPOV", "dwReserved1", "dwReserved2")]


winmm.joyGetDevCapsW.argtypes = [ctypes.c_size_t, ctypes.POINTER(JOYCAPSW), w.UINT]
winmm.joyGetPosEx.argtypes = [w.UINT, ctypes.POINTER(JOYINFOEX)]
JOY_RETURNALL = 0xFF
AXES = "XYZRUV"


def read_joy(num):
    info = JOYINFOEX(dwSize=ctypes.sizeof(JOYINFOEX), dwFlags=JOY_RETURNALL)
    if winmm.joyGetPosEx(num, ctypes.byref(info)):
        raise OSError("joystick unplugged")
    return info


def decode(info, caps):
    """JOYINFOEX -> Rohzustand mit denselben Namen wie unter Linux (K = Knopf, A = Achse)."""
    state = {f"K{i + 1}": 1 for i in range(32) if info.dwButtons >> i & 1}
    for i in range(min(caps.wNumAxes, 6)):
        lo, hi = getattr(caps, f"w{AXES[i]}min"), getattr(caps, f"w{AXES[i]}max")
        v, mid, q = getattr(info, f"dw{AXES[i]}pos"), (lo + hi) / 2, (hi - lo) / 4
        state[f"A{i}"] = -1 if v < mid - q else 1 if v > mid + q else 0
    pov = info.dwPOV
    x = y = 0
    if pov <= 35900:
        x = 1 if 0 < pov < 18000 else -1 if pov > 18000 else 0
        y = -1 if pov > 27000 or pov < 9000 else 1 if 9000 < pov < 27000 else 0
    state["A16"], state["A17"] = x, y
    return state


class Device:
    def __init__(self, num, caps):
        self.num, self.caps, self.path = num, caps, num
        self.ident = [caps.wMid, caps.wPid, caps.szPname]
        self.held = None

    def close(self):
        pass


def gamepads():
    winmm.joyConfigChanged(0)       # sonst bemerkt winmm neu eingesteckte Adapter nicht
    out = []
    for num in range(winmm.joyGetNumDevs()):
        caps = JOYCAPSW()
        if winmm.joyGetDevCapsW(num, ctypes.byref(caps), ctypes.sizeof(caps)) or \
                caps.wNumButtons < 10:
            continue
        try:
            read_joy(num)
        except OSError:
            continue
        out.append(Device(num, caps))
    return out


def wait_press(pads, timeout):
    end = time.monotonic() + timeout
    while True:
        for p in pads:
            now = read_joy(p.num).dwButtons
            new, p.held = now & ~(now if p.held is None else p.held), now
            if new:
                return p
        if time.monotonic() >= end:
            return None
        time.sleep(0.005)


class Source:
    def __init__(self, device):
        self.num, self.caps = device.num, device.caps
        self.state = {}
        self.resync()

    def resync(self):
        self.state = decode(read_joy(self.num), self.caps)

    def frames(self, timeout):
        end = time.monotonic() + timeout
        while True:
            new = decode(read_joy(self.num), self.caps)
            if new != self.state:
                self.state = new
                yield self.state
                return
            if time.monotonic() >= end:
                return
            time.sleep(0.004)

    def grab(self):
        pass        # geht unter Windows nur mit einem Filtertreiber wie HidHide

    ungrab = close = grab


# ---------------------------------------------------------------- Tastatur

class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", w.WORD), ("wScan", w.WORD), ("dwFlags", w.DWORD), ("time", w.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


class MOUSEINPUT(ctypes.Structure):     # bestimmt die Groesse der Union
    _fields_ = [("dx", w.LONG), ("dy", w.LONG), ("mouseData", w.DWORD), ("dwFlags", w.DWORD),
                ("time", w.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _U(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", w.DWORD), ("u", _U)]


user32.SendInput.argtypes = [w.UINT, ctypes.POINTER(INPUT), ctypes.c_int]

# Scancodes statt Zeichen: viele Spiele lesen nur die Position der Taste.
SCAN = {c: 0x10 + i for i, c in enumerate("QWERTYUIOP")}
SCAN |= {c: 0x1E + i for i, c in enumerate("ASDFGHJKL")}
SCAN |= {c: 0x2C + i for i, c in enumerate("ZXCVBNM")}
SCAN |= {c: 0x02 + i for i, c in enumerate("1234567890")}
SCAN |= {"ESC": 0x01, "BACKSPACE": 0x0E, "TAB": 0x0F, "ENTER": 0x1C, "LEFTCTRL": 0x1D,
         "LEFTSHIFT": 0x2A, "SPACE": 0x39, "BACKSLASH": 0x2B, "COMMA": 0x33, "DOT": 0x34,
         "SLASH": 0x35}
EXTENDED = {"UP": 0x48, "LEFT": 0x4B, "RIGHT": 0x4D, "DOWN": 0x50}


class KeyPad:
    def __init__(self):
        self.held = set()

    def set(self, name, down):
        if not down and name not in self.held:
            return
        (self.held.add if down else self.held.discard)(name)
        flags = 0x8 | (0 if down else 0x2) | (0x1 if name in EXTENDED else 0)
        ev = INPUT(type=1, u=_U(ki=KEYBDINPUT(0, SCAN.get(name) or EXTENDED[name], flags, 0, 0)))
        user32.SendInput(1, ctypes.byref(ev), ctypes.sizeof(INPUT))

    def close(self):
        for name in list(self.held):
            self.set(name, False)


# ---------------------------------------------------------------- Xbox-Pad

class XUSB_REPORT(ctypes.Structure):
    _fields_ = [("wButtons", w.WORD), ("bLeftTrigger", ctypes.c_ubyte),
                ("bRightTrigger", ctypes.c_ubyte), ("sThumbLX", ctypes.c_short),
                ("sThumbLY", ctypes.c_short), ("sThumbRX", ctypes.c_short),
                ("sThumbRY", ctypes.c_short)]


def load_vigem():
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent / "vendor"))
    dll = ctypes.CDLL(str(base / "ViGEmClient.dll"))
    for name, args, res in (
            ("vigem_alloc", [], ctypes.c_void_p),
            ("vigem_connect", [ctypes.c_void_p], w.UINT),
            ("vigem_disconnect", [ctypes.c_void_p], None),
            ("vigem_free", [ctypes.c_void_p], None),
            ("vigem_target_x360_alloc", [], ctypes.c_void_p),
            ("vigem_target_add", [ctypes.c_void_p] * 2, w.UINT),
            ("vigem_target_remove", [ctypes.c_void_p] * 2, w.UINT),
            ("vigem_target_free", [ctypes.c_void_p], None),
            ("vigem_target_x360_update", [ctypes.c_void_p] * 2 + [XUSB_REPORT], w.UINT)):
        f = getattr(dll, name)
        f.argtypes, f.restype = args, res
    return dll


class XboxPad:
    OK = 0x20000000
    KEYS = {"DP_UP": 0x1, "DP_DOWN": 0x2, "DP_LEFT": 0x4, "DP_RIGHT": 0x8, "START": 0x10,
            "BACK": 0x20, "L3": 0x40, "R3": 0x80, "LB": 0x100, "RB": 0x200, "A": 0x1000,
            "B": 0x2000, "X": 0x4000, "Y": 0x8000}
    AXES = {"LS_UP": ("sThumbLY", 32767), "LS_DOWN": ("sThumbLY", -32768),
            "RS_UP": ("sThumbRY", 32767), "RS_DOWN": ("sThumbRY", -32768),
            "LT": ("bLeftTrigger", 255), "RT": ("bRightTrigger", 255)}

    def __init__(self):
        try:
            self.dll = load_vigem()
        except OSError as err:
            raise BridgeError(T("ViGEmClient.dll fehlt oder lässt sich nicht laden.")) from err
        self.client = self.dll.vigem_alloc()
        if self.dll.vigem_connect(self.client) != self.OK:
            self.dll.vigem_free(self.client)
            raise BridgeError(T("Für den Xbox-Modus fehlt der kostenlose Treiber ViGEmBus. "
                                "Bitte einmal installieren und den PC neu starten:") +
                              "\n" + VIGEM_URL)
        self.target = self.dll.vigem_target_x360_alloc()
        self.report = XUSB_REPORT()
        if self.dll.vigem_target_add(self.client, self.target) != self.OK:
            self.dll.vigem_target_free(self.target)
            self.dll.vigem_disconnect(self.client)
            self.dll.vigem_free(self.client)
            raise BridgeError(T("Der Xbox-Controller ließ sich nicht nachbilden."))

    def set(self, name, down):
        if name in self.KEYS:
            bit = self.KEYS[name]
            self.report.wButtons = self.report.wButtons | bit if down else \
                self.report.wButtons & ~bit
        else:
            field, value = self.AXES[name]
            setattr(self.report, field, value if down else 0)
        self.dll.vigem_target_x360_update(self.client, self.target, self.report)

    def dpad(self, axis, value):
        for v, name in ((-1, "DP_LEFT"), (1, "DP_RIGHT")) if axis == "x" else \
                ((-1, "DP_UP"), (1, "DP_DOWN")):
            self.set(name, value == v)

    def stick(self, side, x, y):
        """x und y von -1 bis 1, y nach oben"""
        setattr(self.report, f"sThumb{side}X", round(x * 32767))
        setattr(self.report, f"sThumb{side}Y", round(y * 32767))
        self.dll.vigem_target_x360_update(self.client, self.target, self.report)

    def close(self):
        self.dll.vigem_target_remove(self.client, self.target)
        self.dll.vigem_target_free(self.target)
        self.dll.vigem_disconnect(self.client)
        self.dll.vigem_free(self.client)


def has_access(mode):
    return True


def fix_permission():
    return True


def make_xbox():
    return XboxPad()


def make_keyboard(names):
    return KeyPad()


def make_zuiki(start):
    raise BridgeError(T("Der ZUIKI-Modus geht nur unter Linux."))
