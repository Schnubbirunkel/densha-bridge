"""Hintergrund-Thread: liest den Adapter und bedient das nachgebildete Geraet."""
import threading
import time
import traceback
from collections import deque

from .core import (XBOX_LEVERS, ButtonLayer, BridgeError, Decoder, JrEastOut, KeyboardOut,
                   KyotoOut, KyotoStickOut, MeitetsuOut, StepOut, XboxOut)
from .i18n import T
from .util import CONFIG, VERSION, WINDOWS

if WINDOWS:
    from . import windows as backend
else:
    from . import linux as backend

LOG = CONFIG.with_name("densha-bridge-fehler.log")


def same_kind(device, want):
    return device.ident == [want["vid"], want["pid"], want["name"]]


class Engine(threading.Thread):
    """Liest den Adapter und bedient das nachgebildete Geraet. Die Oberflaeche liest nur
    die Attribute und schickt Auftraege ueber submit()."""

    def __init__(self, cfg):
        super().__init__(daemon=True)
        self.device = cfg.get("device")
        self.cal = cfg.get("calibration")
        self.src = self.dec = self.out = self.layer = None
        self.smooth = True         # Fahrhebel glaetten, setzt die Oberflaeche jederzeit
        self.raw = {}              # aktueller Rohzustand (nur Werte ungleich 0)
        self.raw_since = 0.0
        self.pressed = {}
        self.detecting = False
        self.connected = False
        self.mode = None
        self.error = None          # einmalige Meldung fuer die Oberflaeche
        self._last = None
        self._jobs = deque()
        self._quit = False
        self._reported = None

    # --- Auftraege aus der Oberflaeche
    def submit(self, func, *args):
        self._jobs.append((func, args))

    def quit(self):
        self._quit = True
        self.join(2)

    # --- laufen im Hintergrund
    def do_detect(self):
        self.do_stop()
        self._drop()
        self.detecting = True

    def do_use(self, device, cal):
        self.device, self.cal, self.detecting = device, cal, False
        self.dec = Decoder(cal) if cal and self.src else None

    def do_cancel(self, device, cal):
        self._drop()
        self.device, self.cal, self.detecting = device, cal, False

    def do_start(self, mode, cfg):
        self.do_stop()
        if self.dec is None or self.dec.notch is None:
            self.error = T("Hebelstellung nicht lesbar. Beide Hebel sauber einrasten und "
                           "nochmal starten.")
            return
        try:
            self.out = self._make_out(mode, cfg, self.dec.notch)
        except BridgeError as err:
            self.error = str(err)
            return
        self._last = self._levers()
        self.layer = ButtonLayer(self.out)
        try:
            self.src.grab()
        except OSError:
            pass
        self.mode = mode

    def _levers(self):
        if getattr(self.out, "both", False):
            return self.dec.brake, self.dec.power
        return self.dec.notch

    @staticmethod
    def _make_out(mode, cfg, notch):
        if mode == "zuiki":
            return backend.make_zuiki(notch)
        if mode == "xbox":
            return XboxOut(backend.make_xbox(), cfg["xbox_lever"], cfg["xbox_eb"], cfg["bottom"],
                           notch)
        if mode == "meitetsu":
            return MeitetsuOut(backend.make_xbox(), notch)
        if mode == "kyoto":
            if cfg["kyoto_via"] == "stick":
                return KyotoStickOut(backend.make_xbox())
            return KyotoOut(backend.make_keyboard(KyotoOut.names()))
        if mode == "jreast":
            return JrEastOut(backend.make_keyboard(JrEastOut.names()), cfg["jreast"])
        names = {n for n in cfg["keys"].values() if n} | set(KeyboardOut.ARROWS.values())
        return KeyboardOut(backend.make_keyboard(names), cfg["keys"], cfg["bottom"], notch)

    def do_rebind(self, lever, eb):
        if isinstance(self.out, XboxOut):
            self.out.rebind(*XBOX_LEVERS[lever], eb)

    def do_stop(self):
        out, self.out, self.layer, self.mode = self.out, None, None, None
        if out:
            try:
                out.close()
            except OSError:
                pass
            try:
                self.src.ungrab()
            except (OSError, AttributeError):
                pass

    def _drop(self):
        if self.src:
            try:
                self.src.close()
            except OSError:
                pass
        self.src = self.dec = None
        self.connected, self.raw, self.pressed = False, {}, {}

    def _attach(self, dev):
        self.src = backend.Source(dev)
        self.connected = True
        self.dec = Decoder(self.cal) if self.cal else None
        self._publish()

    def _publish(self):
        raw = {k: v for k, v in self.src.state.items() if v}
        if raw != self.raw:
            self.raw, self.raw_since = raw, time.monotonic()

    def _search(self):
        pads = backend.gamepads()
        chosen = None
        if self.detecting:
            end = time.monotonic() + 1
            while pads and chosen is None and time.monotonic() < end and not self._jobs:
                chosen = backend.wait_press(pads, 0.1)
            if chosen:
                self.device = dict(zip(("vid", "pid", "name"), chosen.ident))
                same = [d.path for d in pads if same_kind(d, self.device)]
                self.device["index"] = same.index(chosen.path)
                self.cal, self.detecting = None, False
        elif self.device:
            found = [d for d in pads if same_kind(d, self.device)]
            if found:
                chosen = found[min(self.device.get("index", 0), len(found) - 1)]
        for d in pads:
            if d is not chosen:
                d.close()
        if chosen:
            self._attach(chosen)

    def _cycle(self):
        busy = False
        if self.dec:
            self.dec.smooth = self.smooth
        if self.out:
            busy = self.out.tick(time.monotonic())
            busy = self.layer.tick(time.monotonic()) or busy
        wait = 0.005 if busy or (self.dec and self.dec.pending) else 0.05
        for state in self.src.frames(wait):
            now = time.monotonic()
            self._publish()
            if self.dec:
                self.dec.update(state, now)
                self.pressed = self.dec.buttons(state)
                if self.layer:
                    self.layer.update(self.pressed, now)
        if self.dec:
            now = time.monotonic()
            self.dec.update(self.src.state, now)
            self.pressed = self.dec.buttons(self.src.state)
            if self.out and self._levers() != self._last:
                self._last = self._levers()
                self.layer.notch(self._last, now)

    def report(self, text):
        """Unerwarteten Fehler einmal melden und zum Verschicken aufschreiben."""
        if text == self._reported:
            return
        self._reported = text
        try:
            LOG.write_text(f"Densha Bridge {VERSION}\n{text}", encoding="utf-8")
        except OSError:
            pass
        self.error = T("Unerwarteter Fehler im Programm. Einzelheiten stehen in:") + f"\n{LOG}"

    def run(self):
        while not self._quit:
            try:
                while self._jobs:
                    func, args = self._jobs.popleft()
                    func(*args)
                if self.src:
                    self._cycle()
                else:
                    self._search()
                    if not self.src and not self.detecting:
                        time.sleep(0.3)
            except OSError:
                if self.out:
                    self.error = T("Der Adapter wurde getrennt. Bitte wieder einstecken und "
                                   "neu verbinden.")
                    if not isinstance(self.out, StepOut):  # Zug nicht unter Last weiterfahren lassen
                        try:
                            self.out.notch(-8, 0)     # Notbremse waere Game Over
                            time.sleep(0.3)
                        except OSError:
                            pass
                self.do_stop()
                self._drop()
                time.sleep(0.2)
            except Exception:       # sonst endet der Thread still und nichts reagiert mehr
                self.report(traceback.format_exc())
                self.do_stop()
                self._drop()
                time.sleep(0.5)
        self.do_stop()
        self._drop()
