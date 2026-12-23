"""Linux: Adapter ueber evdev lesen, Geraete ueber uinput und uhid nachbilden."""
import os
import select
import struct
import subprocess
import time

import evdev
from evdev import AbsInfo, UInput, ecodes as e

from .core import ZUIKI_Y, BridgeError
from .i18n import T
from .util import clean_env

MODES = ("zuiki", "xbox", "tastatur")
DEFAULT_MODE = "zuiki"
OWN_PHYS = "densha-bridge"


class Device:
    def __init__(self, dev):
        self.dev = dev
        self.path = dev.path
        self.ident = [dev.info.vendor, dev.info.product, dev.name]

    def close(self):
        self.dev.close()


def gamepads():
    out = []
    for path in sorted(evdev.list_devices(), key=lambda p: (len(p), p)):
        try:
            d = evdev.InputDevice(path)
        except OSError:
            continue
        keys = d.capabilities().get(e.EV_KEY, [])
        own = "py-evdev" in (d.phys or "") or OWN_PHYS in (d.phys or "")
        if not own and sum(e.BTN_JOYSTICK <= k < e.BTN_DIGI or 0x2C0 <= k < 0x2E8
                           for k in keys) >= 10:
            out.append(Device(d))
        else:
            d.close()
    return out


def wait_press(pads, timeout):
    """Das Geraet, an dem innerhalb von 'timeout' eine Taste gedrueckt wird, sonst None."""
    by_fd = {p.dev.fd: p for p in pads}     # InputDevice selbst ist nicht hashbar
    for fd in select.select(list(by_fd), [], [], timeout)[0]:
        if any(ev.type == e.EV_KEY and ev.value == 1 for ev in by_fd[fd].dev.read()):
            return by_fd[fd]
    return None


class Source:
    def __init__(self, device):
        self.dev = device.dev
        self.ranges = {c: (i.min, i.max) for c, i in self.dev.capabilities().get(e.EV_ABS, [])}
        self.state = {}
        self.resync()

    def _digital(self, code, value):
        lo, hi = self.ranges[code]
        mid, q = (lo + hi) / 2, (hi - lo) / 4
        return -1 if value < mid - q else 1 if value > mid + q else 0

    def resync(self):
        self.state = {f"K{k}": 1 for k in self.dev.active_keys()}
        for code in self.ranges:
            self.state[f"A{code}"] = self._digital(code, self.dev.absinfo(code).value)

    def frames(self, timeout):
        """Liefert den Zustand nach jedem vollstaendigen Report des Adapters."""
        if not select.select([self.dev], [], [], timeout)[0]:
            return
        for ev in self.dev.read():
            if ev.type == e.EV_KEY:
                self.state[f"K{ev.code}"] = 1 if ev.value else 0
            elif ev.type == e.EV_ABS and ev.code in self.ranges:
                self.state[f"A{ev.code}"] = self._digital(ev.code, ev.value)
            elif ev.type == e.EV_SYN:
                if ev.code == e.SYN_DROPPED:
                    self.resync()
                yield self.state

    def grab(self):
        self.dev.grab()     # das Spiel soll den rohen Adapter nicht zusaetzlich sehen

    def ungrab(self):
        self.dev.ungrab()

    def close(self):
        self.dev.close()


class UinputPad:
    def __init__(self, caps, **kw):
        try:
            self.ui = UInput(caps, bustype=e.BUS_USB, **kw)
        except (evdev.UInputError, OSError) as err:
            raise BridgeError(T("Kein Zugriff auf /dev/uinput.")) from err

    def write(self, kind, code, value):
        self.ui.write(kind, code, value)
        self.ui.syn()

    def close(self):
        self.ui.close()


class InheritedUInput(UInput):
    """Ein uinput-Geraet, das das Programm vor dem Neustart angelegt hat."""

    def __init__(self, fd, name):
        self.fd, self.name = fd, name
        self.device = self._find_device(fd)


class XboxPad(UinputPad):
    # Linux nennt den X-Knopf des Xbox-Pads BTN_NORTH und den Y-Knopf BTN_WEST.
    KEYS = {"A": e.BTN_SOUTH, "B": e.BTN_EAST, "X": e.BTN_NORTH, "Y": e.BTN_WEST,
            "LB": e.BTN_TL, "RB": e.BTN_TR, "BACK": e.BTN_SELECT, "START": e.BTN_START,
            "L3": e.BTN_THUMBL, "R3": e.BTN_THUMBR}
    AXES = {"LS_UP": (e.ABS_Y, -32768), "LS_DOWN": (e.ABS_Y, 32767),
            "RS_UP": (e.ABS_RY, -32768), "RS_DOWN": (e.ABS_RY, 32767),
            "DP_UP": (e.ABS_HAT0Y, -1), "DP_DOWN": (e.ABS_HAT0Y, 1),
            "LT": (e.ABS_Z, 255), "RT": (e.ABS_RZ, 255)}

    NAME = "Microsoft X-Box 360 pad"

    def __init__(self, fd=None):
        if fd is not None:
            self.ui = InheritedUInput(fd, self.NAME)
            return
        stick, trig = AbsInfo(0, -32768, 32767, 16, 128, 0), AbsInfo(0, 0, 255, 0, 0, 0)
        hat = AbsInfo(0, -1, 1, 0, 0, 0)
        super().__init__({
            e.EV_KEY: [*self.KEYS.values(), e.BTN_MODE],
            e.EV_ABS: [(e.ABS_X, stick), (e.ABS_Y, stick), (e.ABS_Z, trig), (e.ABS_RX, stick),
                       (e.ABS_RY, stick), (e.ABS_RZ, trig), (e.ABS_HAT0X, hat),
                       (e.ABS_HAT0Y, hat)],
        }, vendor=0x045E, product=0x028E, version=0x110, name=self.NAME)

    def set(self, name, down):
        if name in self.KEYS:
            self.write(e.EV_KEY, self.KEYS[name], int(down))
        else:
            code, value = self.AXES[name]
            self.write(e.EV_ABS, code, value if down else 0)

    def handover(self):
        """Gibt den Dateideskriptor heraus. Das Geraet lebt, solange ihn jemand offen haelt."""
        fd, self.ui.fd = self.ui.fd, -1
        self.close()
        return fd

    def dpad(self, axis, value):
        self.write(e.EV_ABS, e.ABS_HAT0X if axis == "x" else e.ABS_HAT0Y, value)


class KeyPad(UinputPad):
    def __init__(self, names):
        self.codes = {n: e.ecodes[f"KEY_{n}"] for n in names if n}
        super().__init__({e.EV_KEY: sorted(self.codes.values())}, name="Densha Bridge Keyboard")

    def set(self, name, down):
        self.write(e.EV_KEY, self.codes[name], int(down))


class ZuikiOut:
    """ZUIKI-Mascon als vollwertiges HID-Geraet.

    Proton zeigt dem Spiel ein uinput-Geraet nur als Xbox-Controller. Ein HID-Geraet bekommt
    dagegen einen hidraw-Knoten, und den reicht Proton mit der Startoption
    PROTON_ENABLE_HIDRAW samt Hersteller- und Produktnummer unveraendert durch.
    Jede Raste hat ihren eigenen Achsenwert, es kann also nichts auseinanderlaufen."""
    VID, PID = 0x0F0D, 0x00C1
    NAME = "One Handle MasCon for Nintendo Switch"
    BITS = {"A": 2, "B": 1, "C": 0, "SELECT": 8, "START": 9}    # A bestaetigt, wie beim Xbox-Pad
    HATS = {(0, -1): 0, (1, -1): 1, (1, 0): 2, (1, 1): 3, (0, 1): 4, (-1, 1): 5, (-1, 0): 6,
            (-1, -1): 7, (0, 0): 8}
    INTERVAL = 0.02     # wie das Original staendig senden, sonst fehlt dem Spiel der Startwert
    # 16 Knoepfe, Steuerkreuz, X/Y/Z/Rz mit je 8 Bit, ein Herstellerbyte, 8 Byte Ausgabe
    DESCRIPTOR = bytes.fromhex(
        "05010905a10115002501350045017501951005091901291081020501250746"
        "3b0175049501651409398142650095018101"
        "26ff0046ff000930093109320935750895048102"
        "0600ff092095018102" "0a212695089102c0")
    _DESTROY, _OUTPUT, _GET, _GET_REPLY, _CREATE2, _INPUT2, _SET, _SET_REPLY = \
        1, 6, 9, 10, 11, 12, 13, 14

    def __init__(self, start=0):
        self.level, self.keys, self.hat, self.next = start, 0, {"x": 0, "y": 0}, 0.0
        try:
            self.fd = os.open("/dev/uhid", os.O_RDWR | os.O_NONBLOCK | os.O_CLOEXEC)
        except OSError as err:
            raise BridgeError(T("Kein Zugriff auf /dev/uhid.")) from err
        d = self.DESCRIPTOR
        try:
            self._write(struct.pack("<I128s64s64sHHIIII", self._CREATE2, self.NAME.encode(),
                                    OWN_PHYS.encode(), b"", len(d), e.BUS_USB, self.VID, self.PID,
                                    0x111, 0) + d)
            self.send()
        except OSError as err:
            os.close(self.fd)
            raise BridgeError(T("Der ZUIKI-Mascon ließ sich nicht nachbilden.")) from err

    def _write(self, data):
        os.write(self.fd, data)

    def report(self):
        hat = self.HATS[(self.hat["x"], self.hat["y"])]
        return struct.pack("<HBBBBBB", self.keys, hat, 0x80, ZUIKI_Y[self.level], 0x80, 0x80, 0)

    def send(self):
        r = self.report()
        self._write(struct.pack("<IH", self._INPUT2, len(r)) + r)

    def notch(self, n, now):
        self.level = n
        self.send()

    def pause(self):
        pass                    # jede Raste ist eindeutig, es gibt nichts abzugleichen

    resume = pause

    def button(self, name, down):
        bit = 1 << self.BITS[name]
        self.keys = self.keys | bit if down else self.keys & ~bit
        self.send()

    def dpad(self, axis, value):
        self.hat[axis] = value
        self.send()

    def tick(self, now):
        while True:         # Anfragen des Kernels beantworten, sonst wartet er bis zu 5 s
            try:
                ev = os.read(self.fd, 4380)
            except BlockingIOError:
                break
            kind, req = struct.unpack_from("<II", ev)
            if kind == self._GET:
                self._write(struct.pack("<IIHH", self._GET_REPLY, req, 5, 0))   # EIO
            elif kind == self._SET:
                self._write(struct.pack("<IIH", self._SET_REPLY, req, 0))
        if now >= self.next:
            self.next = now + self.INTERVAL
            self.send()
        return True

    def close(self):
        try:
            self._write(struct.pack("<I", self._DESTROY))
        finally:
            os.close(self.fd)


STEAM_OPTION = f"PROTON_ENABLE_HIDRAW=0x{ZuikiOut.VID:04X}/0x{ZuikiOut.PID:04X} %command%"

RULES = """KERNEL=="uinput", SUBSYSTEM=="misc", TAG+="uaccess", OPTIONS+="static_node=uinput"
KERNEL=="uhid", SUBSYSTEM=="misc", TAG+="uaccess", OPTIONS+="static_node=uhid"
SUBSYSTEM=="hidraw", KERNELS=="0003:0F0D:00C1.*", MODE="0660", TAG+="uaccess"
"""


def has_access(mode):
    return os.access("/dev/uhid" if mode == "zuiki" else "/dev/uinput", os.R_OK | os.W_OK)


def fix_permission():
    """Fragt einmal nach dem Passwort. True, wenn die Einrichtung durchlief."""
    script = (f"cat > /etc/udev/rules.d/60-densha-uinput.rules <<'EOF'\n{RULES}EOF\n"
              "printf 'uinput\\nuhid\\n' > /etc/modules-load.d/densha-uinput.conf && "
              "{ modprobe -a uinput uhid || true; } && udevadm control --reload && "
              "udevadm trigger --sysname-match=uinput --sysname-match=uhid && udevadm settle")
    try:
        ok = subprocess.run(["pkexec", "sh", "-c", script], env=clean_env()).returncode == 0
    except OSError:
        return False
    time.sleep(0.2)
    return ok


def make_xbox():
    return XboxPad()


def inherit_xbox(fd):
    """Uebernimmt das Xbox-Pad des Programms vor dem Neustart, sonst None."""
    try:
        if os.fstat(fd).st_rdev != os.stat("/dev/uinput").st_rdev:
            return None
        os.set_inheritable(fd, False)
        return XboxPad(fd)
    except OSError:
        return None


def make_keyboard(names):
    return KeyPad(names)


def make_zuiki(start):
    return ZuikiOut(start)
