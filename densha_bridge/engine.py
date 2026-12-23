"""Hintergrund-Thread: liest den Adapter und bedient das nachgebildete Geraet."""
import threading
import time
import traceback
from collections import deque

from .core import (XBOX_LEVERS, ButtonLayer, BridgeError, Decoder, KeyboardOut, MeitetsuOut,
                   StepOut, XboxOut)
from .i18n import T
from .util import CONFIG, VERSION, WINDOWS

if WINDOWS:
    from . import windows as backend
else:
    from . import linux as backend

LOG = CONFIG.with_name("densha-bridge-fehler.log")


def same_kind(device, want):
    return device.ident == [want["vid"], want["pid"], want["name"]]


class KeptPad:
    """Das Xbox-Pad fuer eine Verbindung. close() laesst nur alles los: MEITETSU erkennt im
    laufenden Spiel kein neues Pad. Es bleibt deshalb angemeldet, solange der Adapter abgezogen ist
    oder das Programm nach einem Update neu startet. Trennen und Beenden melden es ab."""

    def __init__(self, pad):
        self.pad, self.held = pad, set()

    def set(self, name, down):
        (self.held.add if down else self.held.discard)(name)
        self.pad.set(name, down)

    def dpad(self, axis, value):
        self.pad.dpad(axis, value)

    def close(self):
        for name in list(self.held):
            self.set(name, False)
        for axis in "xy":
            self.pad.dpad(axis, 0)


class Engine(threading.Thread):
    """Liest den Adapter und bedient das nachgebildete Geraet. Die Oberflaeche liest nur
    die Attribute und schickt Auftraege ueber submit()."""

    def __init__(self, cfg):
        super().__init__(daemon=True)
        self.device = cfg.get("device")
        self.cal = cfg.get("calibration")
        self.src = self.dec = self.out = self.layer = None
        self.pad = None            # das angemeldete Xbox-Pad, siehe KeptPad
        self.auto = None           # (Modus, Einstellungen): verbinden, sobald die Hebel lesbar sind
        self.handover = False      # beim Beenden das Pad nicht abmelden, sondern weitergeben
        self.pad_fd = None         # das weitergegebene Pad
        self.smooth = True         # Fahrhebel glaetten, setzt die Oberflaeche jederzeit
        self.raw = {}              # aktueller Rohzustand (nur Werte ungleich 0)
        self.raw_since = 0.0
        self.pressed = {}
        self.detecting = False
        self.connected = False
        self.mode = None
        self.error = None          # einmalige Meldung fuer die Oberflaeche
        self.log = deque(maxlen=20000)      # die letzten Messwerte, siehe recording()
        self._last = self._levers = None
        self._jobs = deque()
        self._quit = False
        self._reported = None

    def note(self, kind, value):
        self.log.append((round(time.monotonic(), 4), kind, value))

    def recording(self):
        """Was der Adapter gemeldet hat, was daraus gelesen und was gesendet wurde."""
        return {"version": VERSION, "mode": self.mode, "smooth": self.smooth,
                "device": self.device, "calibration": self.cal, "events": list(self.log)}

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
        self.auto = None
        self._stop()
        if self.dec is None or self.dec.notch is None:
            self.error = T("Hebelstellung nicht lesbar. Beide Hebel sauber einrasten und "
                           "nochmal starten.")
            return
        self._cfg = cfg
        try:
            self.out = self._make_out(mode, cfg, self.dec.notch)
        except BridgeError as err:
            self.error = str(err)
            return
        self._last = self.dec.notch
        if isinstance(self.out, StepOut):
            send = self.out.pad.set

            def noted(name, down):
                self.note("key", [name, int(down)])
                send(name, down)
            self.out.pad.set = noted
        self.note("start", mode)
        self.layer = ButtonLayer(self.out)
        try:
            self.src.grab()
        except OSError:
            pass
        self.mode = mode

    def _make_out(self, mode, cfg, notch):
        if mode not in ("xbox", "meitetsu"):
            self._close_pad()       # das Spiel soll nicht zwei Controller sehen
        elif self.pad is None:
            self.pad = backend.make_xbox()
        if mode == "zuiki":
            return backend.make_zuiki(notch)
        if mode == "xbox":
            return XboxOut(KeptPad(self.pad), cfg["xbox_lever"], cfg["xbox_eb"], cfg["bottom"],
                           notch)
        if mode == "meitetsu":
            return MeitetsuOut(KeptPad(self.pad), notch)
        names = {n for n in cfg["keys"].values() if n} | set(KeyboardOut.ARROWS.values())
        return KeyboardOut(backend.make_keyboard(names), cfg["keys"], cfg["bottom"], notch)

    def do_rebind(self, lever, eb):
        if isinstance(self.out, XboxOut):
            self.out.rebind(*XBOX_LEVERS[lever], eb)

    def do_stop(self):
        self.auto = None
        self._stop()
        self._close_pad()

    def _close_pad(self):
        pad, self.pad = self.pad, None
        if pad:
            pad.close()

    def _stop(self):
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
            self.note("raw", raw)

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
            levers = [self.dec.brake, self.dec.power]
            if levers != self._levers:
                self._levers = levers
                self.note("levers", levers)
            if self.auto and not self.out and self.dec.notch is not None:
                self.do_start(*self.auto)
            if self.out and self.dec.notch != self._last:
                self._last = self.dec.notch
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
                    self.error = T("Der Adapter wurde getrennt. Wieder einstecken, dann geht es "
                                   "von selbst weiter.")
                    self.auto = self.mode, self._cfg
                    if not isinstance(self.out, StepOut):  # Zug nicht unter Last weiterfahren lassen
                        try:
                            self.out.notch(-8, 0)     # Notbremse waere Game Over
                            time.sleep(0.3)
                        except OSError:
                            pass
                self._stop()
                self._drop()
                time.sleep(0.2)
            except Exception:       # sonst endet der Thread still und nichts reagiert mehr
                self.report(traceback.format_exc())
                self.do_stop()
                self._drop()
                time.sleep(0.5)
        self._stop()
        self._drop()
        if self.pad and self.handover:
            self.pad_fd, self.pad = self.pad.handover(), None
        self._close_pad()
