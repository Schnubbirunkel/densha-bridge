"""Hebel-Dekodierung und Ausgabelogik, unabhaengig vom Betriebssystem.

Hebel-Kodierung und ZUIKI-Achsenwerte stammen aus der Dokumentation und den
Projekten von Marc Riera (ddgo-converter, OpenBVE-Plugin DenshaDeGoInput).
"""
import math
from collections import deque

from .i18n import T


class BridgeError(Exception):
    """Fehler mit einem Text, der so in der Oberflaeche erscheint."""


# Bremse: Stufe -> gedrueckte Leitungen (1=L1, 2=L2, 4=R1, 8=R2). 9 = Notbremse.
BRAKE_BITS = {0: 14, 1: 13, 2: 12, 3: 11, 4: 10, 5: 9, 6: 8, 7: 7, 8: 6, 9: 0}
BRAKE_FROM_BITS = {v: k for k, v in BRAKE_BITS.items()}
# Fahrhebel: Stufe -> (Dreieck, Links, Rechts)
POWER_BITS = {0: (0, 1, 1), 1: (1, 0, 1), 2: (0, 0, 1),
              3: (1, 1, 0), 4: (0, 1, 0), 5: (1, 0, 0)}
POWER_FROM_BITS = {v: k for k, v in POWER_BITS.items()}

# Gemeinsame Stufe: -9 Notbremse, -8..-1 Bremse, 0 Neutral, 1..5 Fahren
ZUIKI_Y = {-9: 0x00, -8: 0x05, -7: 0x13, -6: 0x20, -5: 0x2E, -4: 0x3C, -3: 0x49,
           -2: 0x57, -1: 0x65, 0: 0x80, 1: 0x9F, 2: 0xB7, 3: 0xCE, 4: 0xE6, 5: 0xFF}

BUTTONS = ("A", "B", "C", "START", "SELECT")


def notch_name(n):
    return T("NOTBREMSE") if n == -9 else "N" if n == 0 else f"B{-n}" if n < 0 else f"P{n}"


def combine(brake, power):
    """Zwei Hebel -> eine Stufe. Die Bremse hat immer Vorrang."""
    return -brake if brake else power


class CalibrationError(Exception):
    pass


def _vector(snaps, code):
    return tuple(s.get(code, 0) for s in snaps)


def analyse_brake(brake_snaps):
    """10 Rohzustaende (geloest, B1..B8, Notbremse) -> Zuordnung der 4 Leitungen."""
    codes = sorted(set().union(*brake_snaps))
    brake = {}
    for bit in (1, 2, 4, 8):
        want = tuple(1 if BRAKE_BITS[n] & bit else 0 for n in range(10))
        hits = [c for c in codes if c.startswith("K") and _vector(brake_snaps, c) == want]
        if not hits:
            raise CalibrationError(
                T("Die Bremsstufen passen nicht zum bekannten Muster. Meist war ein Hebel nicht "
                  "sauber eingerastet. Bitte diesen Hebel noch einmal durchgehen."))
        brake[str(bit)] = hits[0]
    return brake


def analyse_power(power_snaps):
    """6 Rohzustaende (N, P1..P5) -> Zuordnung der 3 Leitungen."""
    codes = sorted(set().union(*power_snaps))
    tri_want = tuple(POWER_BITS[n][0] for n in range(6))
    tri = [c for c in codes if c.startswith("K") and _vector(power_snaps, c) == tri_want]
    if not tri:
        raise CalibrationError(
            T("Der Fahrhebel passt nicht zum bekannten Muster. Bitte noch einmal durchgehen."))
    power = {"tri": tri[0]}
    left_want = tuple(POWER_BITS[n][1] for n in range(6))
    right_want = tuple(POWER_BITS[n][2] for n in range(6))
    left = [c for c in codes if c.startswith("K") and _vector(power_snaps, c) == left_want]
    right = [c for c in codes if c.startswith("K") and _vector(power_snaps, c) == right_want]
    if left and right:
        power.update(kind="buttons", left=left[0], right=right[0])
    else:
        for c in (c for c in codes if c.startswith("A")):
            n, p1, p2, p3, p4, p5 = _vector(power_snaps, c)
            if p1 == p2 and p3 == p4 and len({p1, p3, p5}) == 3:
                if n == p1:
                    raise CalibrationError(
                        T("Dieser Adapter meldet Neutral genauso wie P2. Das lässt sich nicht "
                          "trennen, du brauchst einen anderen Adapter."))
                power.update(kind="axis", axis=c, left=p3, right=p1,
                             neutral="left" if n == p3 else "idle")
                break
        else:
            raise CalibrationError(
                T("Der Adapter liefert für den Fahrhebel keine brauchbaren Richtungen. "
                  "Bitte noch einmal durchgehen, sonst anderen Adapter verwenden."))

    return power


class Decoder:
    """Rohzustand -> entprellte Hebelstufen. Zeit wird uebergeben (testbar)."""
    SETTLE = 0.03        # so lange muss eine Stufe anliegen
    SETTLE_POWER = 0.12  # Fahrstufe, die auch nur ein Zwischenbild beim Umschalten sein kann
    SETTLE_EB = 0.20     # Adapter melden kurz faelschlich Notbremse, im Spiel waere das das Ende
    SETTLE_P3_P5 = 0.12  # P5 direkt nach P3: P4 war zu kurz fuer den Adapter, oder P5 ist falsch
    SETTLE_JUMP = 0.4    # P5 von weiter unten, fast immer falsch
    SETTLE_GUESS = 0.25  # "nichts gedrueckt" weit weg von Neutral

    def __init__(self, cal):
        self.cal = cal
        self.smooth = True                  # Zwischenbilder des Fahrhebels abwarten
        self.brake = self.power = None      # gueltige Stufen
        self.near = 0                       # Fahrstufe, bei der der Hebel zuletzt sicher war
        self._pend = {"brake": None, "power": None}

    def _raw_brake(self, s):
        bits = sum(int(b) for b, c in self.cal["brake"].items() if s.get(c, 0))
        return BRAKE_FROM_BITS.get(bits)    # None = zwischen zwei Rasten

    def _raw_power(self, s):
        """-> (Stufe oder None, noetige Haltezeit)"""
        p = self.cal["power"]
        tri = 1 if s.get(p["tri"], 0) else 0
        if p["kind"] == "buttons":
            left, right = (1 if s.get(p[k], 0) else 0 for k in ("left", "right"))
            n = POWER_FROM_BITS.get((tri, left, right))
        else:
            v = s.get(p["axis"], 0)
            left, right = int(v == p["left"]), int(v == p["right"])
            n = POWER_FROM_BITS.get((tri, left, right))
            # Steuerkreuz als Hat/Achse kann links+rechts (= Neutral) nicht darstellen
            if p["neutral"] == "left" and n == 4 and self.near < 3:
                n = 0
            if p["neutral"] == "idle" and n is None and not tri:
                if self.near <= 1:
                    return 0, self.SETTLE
                return 0, self.SETTLE_GUESS
        if n is None:
            return None, self.SETTLE
        if n and abs(n - self.near) <= 1:
            self.near = n       # auch wenn die Stufe zum Uebernehmen zu kurz da war
        elif n == 5 and self.power not in (None, 4):
            # P5 ist Dreieck allein. Das bleibt auch neben P1 und P3 uebrig, wenn zwischen zwei
            # Rasten der andere Kontakt schon offen ist (im Video: nach P1 bis 0,3 s, nach P3
            # hoechstens 0,1 s). Beim zuegigen Schalten fehlt P4 aber auch manchmal wirklich.
            return n, self.SETTLE_P3_P5 if self.near == 3 else self.SETTLE_JUMP
        return n, self.SETTLE

    def _lines(self, n):
        """Leitungen, die der Adapter bei Fahrstufe n meldet."""
        tri, left, right = POWER_BITS[n]
        neutral = self.cal["power"].get("neutral")      # nur bei Steuerkreuz als Achse
        if n == 0 and neutral:
            left, right = int(neutral == "left"), 0
        return {name for name, on in zip("TLR", (tri, left, right)) if on}

    def _doubtful(self, n):
        """Die drei Kontakte schalten nie genau gleichzeitig. Dazwischen entstehen Muster, die
        wie andere Stufen aussehen. Sicher ist nur eine Nachbarstufe, die beim Wechsel in die
        Gegenrichtung nicht vorkommen kann."""
        if self.power is None or n is None or n == self.power:
            return False
        if abs(n - self.power) > 1:
            return True
        other = 2 * self.power - n
        return 0 <= other <= 5 and self._lines(n) <= self._lines(self.power) | self._lines(other)

    def _settle(self, which, value, hold, now):
        if value is None or value == getattr(self, which):
            self._pend[which] = None
            return
        pend = self._pend[which]
        if pend is None or pend[0] != value:
            self._pend[which] = pend = (value, now)
        if now - pend[1] >= hold - 1e-9:
            setattr(self, which, value)
            if which == "power":
                self.near = value
            self._pend[which] = None

    def update(self, state, now):
        b = self._raw_brake(state)
        self._settle("brake", b, self.SETTLE_EB if b == 9 else self.SETTLE, now)
        p, hold = self._raw_power(state)
        if self.smooth and self._doubtful(p):
            hold = max(hold, self.SETTLE_POWER)
        self._settle("power", p, hold, now)

    @property
    def pending(self):
        return any(self._pend.values())

    @property
    def notch(self):
        if self.brake is None or self.power is None:
            return None
        return combine(self.brake, self.power)

    def buttons(self, state):
        return {n: bool(state.get(c, 0)) for n, c in self.cal["buttons"].items()}


class StepOut:
    """Relative Ausgabe: das Spiel bekommt Einzelschritte, wir zaehlen mit.

    Im Spiel beginnt jede Fahrt auf B8. Steht der Bremshebel dann auch auf B8, stimmt der
    Zaehler von selbst. Die Notbremse taugt nicht zum Abgleich, sie beendet die Fahrt.
    Danach gleicht P5 aus (ein paar Schritte zu viel schaden dort nicht), und mit
    pause()/resume() laesst sich der Hebel verstellen, ohne dass das Spiel etwas merkt.
    'pad' muss set(name, down), dpad(axis, value) und close() koennen."""
    START, TOP, EXTRA = -8, 5, 3
    PRESS, GAP = 0.05, 0.05     # auch bei 30 Bildern/s sicher ein Bild lang sichtbar
    MAP = {}

    def __init__(self, pad, up, down, eb, bottom, start=None):
        self.pad, self.up, self.down, self.eb, self.bottom = pad, up, down, eb, bottom
        self.target = self.current = self.START     # gesendet wird erst beim ersten Hebelzug
        self.lever = start
        self.paused = False
        self.queue = deque()
        self.held = None
        self.next = 0.0

    def rebind(self, up, down, eb):
        """Andere Bedienelemente nehmen, ohne das Geraet abzumelden."""
        if self.held is not None:
            self.pad.set(self.held, False)
            self.held = None
        self.up, self.down, self.eb = up, down, eb
        self.queue.clear()
        self.target = self.current = self.START     # bisher kam im Spiel nichts an

    def pause(self):
        self.paused = True

    def resume(self):
        """Der Hebel steht jetzt auf der Stufe, die das Spiel anzeigt."""
        self.paused = False
        if self.lever is not None:
            self.queue.clear()
            self.target = self.current = max(self.lever, self.bottom)

    def notch(self, n, now):
        self.lever = n
        if self.paused:
            return
        if n == -9 and self.target != -9 and self.eb:
            self.queue.clear()
            self.queue.append(self.eb)
            self.current = self.bottom
        elif n == self.TOP and self.target != self.TOP:
            # fehlende Schritte nachholen: der Zaehler tut so, als stuende das Spiel tiefer
            self.current -= self.EXTRA
        self.target = n

    def tick(self, now):
        """True, solange noch Schritte ausstehen."""
        if now < self.next:
            return True
        if self.held is not None:
            self.pad.set(self.held, False)
            self.held, self.next = None, now + self.GAP
            return True
        if self.queue:
            name = self.queue.popleft()
        else:
            goal = max(self.target, self.bottom)
            if goal == self.current:
                return False
            name = self.up if goal > self.current else self.down
            self.current += 1 if goal > self.current else -1
        self.pad.set(name, True)
        self.held, self.next = name, now + self.PRESS
        return True

    def button(self, name, down):
        target = self.MAP.get(name)
        if target:
            self.pad.set(target, down)

    def dpad(self, axis, value):
        self.pad.dpad(axis, value)

    def close(self):
        self.pad.close()


# Womit das Spiel im Xbox-Modus die Stufen schaltet: (hoch, runter)
XBOX_LEVERS = {"ls": ("LS_UP", "LS_DOWN"), "rs": ("RS_UP", "RS_DOWN"),
               "dpad": ("DP_UP", "DP_DOWN"), "bumper": ("RB", "LB"), "trigger": ("RT", "LT")}
XBOX_EB = ["", "X", "Y", "A", "B", "LB", "RB", "LT", "RT", "L3", "R3"]


class XboxOut(StepOut):
    # Im Spiel: A = Hupe und Bestaetigen, B = Zurueck, X = Notbremse, Y = Neustart (Casual)
    MAP = {"A": "A", "B": "B", "C": "Y", "START": "START", "SELECT": "BACK"}

    def __init__(self, pad, lever, eb, bottom, start=None):
        super().__init__(pad, *XBOX_LEVERS[lever], eb, bottom, start)


class MeitetsuOut(StepOut):
    """Japanese Rail Sim: Operating the MEITETSU Line, ueber dessen Xbox-Belegung.

    A = eine Stufe Richtung Fahren, Y = eine Richtung Bremse, X = Neutral. Das Spiel kennt
    P5..N..B7, ab B7 fuehrt langes Y in die Notbremse. A und B steuern die Menues, verstellen
    aber waehrend der Fahrt auch die Stufe. Danach ist die Stufe im Spiel unbekannt, und der
    naechste Hebelzug gleicht ab: auf B7 mit genug Schritten (loest die Bremse nicht), sonst
    ueber Neutral."""
    MAP = {"A": "A", "B": "B", "C": "LB", "START": "START", "SELECT": "BACK"}
    UP, DOWN, NEUTRAL = "A", "Y", "X"
    BOTTOM = -7
    # Reicht von jeder Stufe bis B7. Steht das Spiel auf Notbremse, holt es erst ein A zurueck.
    ALL = (DOWN, UP) + (DOWN,) * (StepOut.TOP - BOTTOM)     # von hinten gelesen

    def __init__(self, pad, start=None):
        super().__init__(pad, self.UP, self.DOWN, "", self.BOTTOM, start)
        self.target = self.current = self.BOTTOM    # gesendet wird erst beim ersten Hebelzug
        self.unsure = True          # Stufe im Spiel unbekannt
        self.sync = []              # Tasten bis B7, die zum Abgleich noch fehlen

    def resume(self):
        self.paused = False         # der naechste Hebelzug gleicht ab

    def notch(self, n, now):
        if self.paused:
            self.unsure = True
            return
        self.target = n
        if self.unsure:
            self.unsure, self.sync = False, list(self.ALL)

    def _next(self):
        """-> Taste fuer den naechsten Schritt oder None"""
        goal = max(self.target, self.BOTTOM)
        if self.sync:
            if goal == self.BOTTOM:
                self.current = self.BOTTOM
                return self.sync.pop()
            self.sync, self.current = [], 0
            return self.NEUTRAL
        if self.target == -9 and self.current == self.BOTTOM:
            self.current = -9
            return self.DOWN
        if self.current in (self.target, goal):
            return None
        if goal == 0 or goal * self.current < 0:
            self.current = 0
            return self.NEUTRAL
        up = goal > self.current
        if self.current == -9:
            self.current = self.BOTTOM
        else:
            self.current += 1 if up else -1
        return self.UP if up else self.DOWN

    def tick(self, now):
        if self.current == self.target == -9 and self.held:
            return False            # Notbremse: Y gedrueckt lassen, solange der Hebel dort steht
        if now < self.next:
            return True
        if self.held is not None:
            self.pad.set(self.held, False)
            self.held, self.next = None, now + self.GAP
            return True
        name = self._next()
        if name is None:
            return False
        self.pad.set(name, True)
        self.held, self.next = name, now + self.PRESS
        return True

    def button(self, name, down):
        if down and name in ("A", "B"):
            self.unsure = True
        super().button(name, down)


class KeyboardOut(StepOut):
    ARROWS = {("x", -1): "LEFT", ("x", 1): "RIGHT", ("y", -1): "UP", ("y", 1): "DOWN"}

    def __init__(self, pad, keys, bottom, start=None):
        self.MAP = keys
        super().__init__(pad, keys["hoch"], keys["runter"], keys["notbremse"], bottom, start)

    def dpad(self, axis, value):
        for v in (-1, 1):
            self.pad.set(self.ARROWS[(axis, v)], value == v)


class Handle:
    """Ein Hebel im Spiel mit Tasten fuer eine Stufe Richtung Fahren (up), eine Richtung Bremse
    (down), Neutral und Notbremse. Die Taste fuer Neutral gilt aus jeder Stellung und gleicht
    deshalb den Zaehler ab."""

    def __init__(self, up, down, neutral, eb=None, bottom=0):
        self.up, self.down, self.neutral, self.eb, self.bottom = up, down, neutral, eb, bottom
        self.goal = 0
        self.current = None         # Stufe im Spiel, None = unbekannt

    def step(self):
        """-> Taste fuer den naechsten Schritt oder None"""
        goal = -9 if self.goal == -9 else max(self.goal, self.bottom)
        if goal == self.current:
            return None
        if goal == -9:
            self.current = -9
            return self.eb
        if self.current is None and goal == -8 == self.bottom and not self.eb:
            self.current = 0        # ganz bis zum Anschlag geht auch ohne vorher zu loesen
        elif self.current in (None, -9) or goal == 0 or goal * self.current < 0:
            self.current = 0
            return self.neutral
        up = goal > self.current
        self.current += 1 if up else -1
        return self.up if up else self.down


class HandleOut(StepOut):
    """Ausgabe ueber einen oder zwei Hebel im Spiel. Unterklassen setzen handles und goals()."""
    both = False        # True: notch() bekommt (Bremse, Fahren) statt der gemeinsamen Stufe
    moved = False       # gesendet wird erst beim ersten Hebelzug
    handles = ()

    def forget(self):
        """Stufen im Spiel unbekannt, der naechste Hebelzug gleicht ab."""
        self.moved = False
        for h in self.handles:
            h.current = None

    def resume(self):
        self.paused = False

    def notch(self, n, now):
        if self.paused:
            self.forget()
            return
        self.moved = True
        for h, goal in zip(self.handles, self.goals(n)):
            h.goal = goal

    def tick(self, now):
        if now < self.next:
            return True
        if self.held is not None:
            self.pad.set(self.held, False)
            self.held, self.next = None, now + self.GAP
            return True
        name = next(filter(None, (h.step() for h in self.handles)), None) if self.moved else None
        if name is None:
            return False
        self.pad.set(name, True)
        self.held, self.next = name, now + self.PRESS
        return True


class JrEastOut(HandleOut, KeyboardOut):
    """JR EAST Train Simulator, ueber dessen feste Tastenbelegung.

    Zuege mit einem Hebel (etwa E233): Q = Richtung Bremse, Z = Richtung Fahren, S = Neutral,
    1 = Notbremse. Zuege mit zwei Hebeln (etwa 211): Bremse mit Punkt, Komma, M und /, Fahren mit
    Z, A und S. Das Spiel wertet Buchstaben aus, die Namen hier meinen aber die Lage auf der
    US-Tastatur. Auf einer deutschen liegt Z dort, wo die US-Tastatur Y hat, und die Taste, die
    Windows der US-Taste / zuordnet, ist das # (BACKSLASH)."""
    KEYS = {"A": "ENTER", "B": "SPACE", "C": "E", "START": "ESC", "SELECT": "C"}
    LAYOUTS = {"qwerty": ("Z", "SLASH"), "qwertz": ("Y", "BACKSLASH")}

    def __init__(self, pad, cfg):
        KeyboardOut.__init__(self, pad, {**self.KEYS, "hoch": "", "runter": "", "notbremse": ""}, -8)
        z, slash = self.LAYOUTS[cfg["layout"]]
        self.both = cfg["levers"] == 2
        if self.both:
            self.handles = [Handle("COMMA", "DOT", "M", slash, -cfg["brakes"]), Handle(z, "A", "S")]
        else:
            self.handles = [Handle(z, "Q", "S", "1", -cfg["brakes"])]

    @classmethod
    def names(cls):
        """Alle Tasten, die vorkommen koennen."""
        return {"Q", "S", "1", "DOT", "COMMA", "M", "A", *cls.KEYS.values(),
                *cls.ARROWS.values(), *(k for keys in cls.LAYOUTS.values() for k in keys)}

    def goals(self, n):
        return (-n[0], n[1]) if self.both else (n,)


class Dial:
    """Ein Hebel im Spiel, der dem Winkel eines Sticks folgt. Jede Stufe hat ihren eigenen Winkel,
    es kann also nichts verrutschen. Der Stick rollt von Stufe zu Stufe und bleibt dort stehen. In
    Stufe 0 laesst er nach kurzer Zeit los: dann steht der Hebel im Spiel sowieso auf 0, und in
    Menues bewegt sich nichts."""
    STEP, HOLD = 0.04, 0.15

    def __init__(self, side, angles):
        self.side, self.angles = side, angles       # Grad, 0 = rechts, 90 = oben
        self.goal = self.pos = None                 # pos None = Stick losgelassen
        self.level = None                           # zuletzt verlangte Stufe
        self.next = 0.0

    def set(self, level):
        if level != self.level:
            self.level = self.goal = level

    def tick(self, pad, now):
        """True, solange der Stick noch unterwegs ist."""
        if now < self.next:
            return True
        if self.pos == self.goal:
            if self.pos == 0:
                self.goal = self.pos = None
                pad.stick(self.side, 0, 0)
            return False
        if self.goal is None:
            return False
        if self.pos is None:
            self.pos = 0
        else:
            self.pos += 1 if self.goal > self.pos else -1
        angle = math.radians(self.angles[self.pos])
        pad.stick(self.side, math.cos(angle), math.sin(angle))
        self.next = now + (self.HOLD if self.pos == self.goal == 0 else self.STEP)
        return True


class KyotoOut(HandleOut, KeyboardOut):
    """Japanese Rail Sim: Journey to Kyoto, ueber dessen Standard-Tasten.

    Zwei getrennte Hebel. Fahren 0..4: X = eine Stufe mehr, D = eine weniger (unter 0 beginnt die
    elektrische Bremse, deshalb nie mit D bis 0), S = aus. Bremse D, 1..7, Notbremse: rechts =
    staerker, links = schwaecher, hoch = loesen. Das Steuerkreuz des Xbox-Controllers taugt nicht
    zum Fahren, im echten Spiel unter Proton kam es nicht an."""
    KEYS = {"A": "ENTER", "B": "ESC", "C": "W", "START": "ESC", "SELECT": "SPACE"}
    TOP, EMERGENCY = 4, -8          # Notbremse ist hier einfach die Stufe nach B7
    both = True

    def __init__(self, pad):
        KeyboardOut.__init__(self, pad, {**self.KEYS, "hoch": "", "runter": "", "notbremse": ""}, -8)
        self.brake = Handle("LEFT", "RIGHT", "UP", bottom=self.EMERGENCY)
        self.power = Handle("X", "D", "S")
        self.handles = [self.brake, self.power]

    @classmethod
    def names(cls):
        """Alle Tasten, die vorkommen koennen."""
        return {"X", "D", "S", *cls.KEYS.values(), *cls.ARROWS.values()}

    def goals(self, n):
        return self.EMERGENCY if n[0] == 9 else max(-n[0], -7), min(n[1], self.TOP)

    def notch(self, n, now):
        super().notch(n, now)
        if self.brake.current == self.EMERGENCY != self.brake.goal:
            self.brake.current = None   # aus der Notbremse kommen Schritte nicht sicher an

    def tick(self, now):
        if self.held == "RIGHT" and self.brake.goal == self.brake.current == self.EMERGENCY:
            return False            # gedrueckt lassen, die Notbremse braucht langes Druecken
        return super().tick(now)

    def dpad(self, axis, value):
        if value:
            self.forget()           # die Pfeile verstellen waehrend der Fahrt die Bremse
        super().dpad(axis, value)


class KyotoStickOut(StepOut):
    """Journey to Kyoto ueber die Xbox-Belegung TYPE-A: linker Stick = Fahren 0..4, rechter Stick =
    Bremse D, 1..7, Notbremse. Die Winkel sind aus der Anzeige im Spiel abgemessen."""
    MAP = {"A": "A", "B": "B", "C": "RB", "START": "START", "SELECT": "LB"}
    POWER = (48, 25, -15, -55, -95)
    BRAKE = (165, 189, 211, 234, 256, 278, 300, 323, 364)
    both = True

    def __init__(self, pad):
        super().__init__(pad, "", "", "", -8)
        self.power, self.brake = Dial("L", self.POWER), Dial("R", self.BRAKE)

    def resume(self):
        self.paused = False

    def notch(self, n, now):
        if not self.paused:
            self.brake.set(8 if n[0] == 9 else min(n[0], 7))
            self.power.set(min(n[1], 4))

    def tick(self, now):
        busy = self.power.tick(self.pad, now)
        return self.brake.tick(self.pad, now) or busy


class ButtonLayer:
    """SELECT gehalten + A/B/C = Steuerkreuz hoch/runter/rechts, + Hebel = nur abgleichen.
    SELECT allein wird erst beim Loslassen gesendet."""
    PADS = {"A": ("y", -1), "B": ("y", 1), "C": ("x", 1)}
    TAP = 0.05

    def __init__(self, out):
        self.out = out
        self.prev = dict.fromkeys(BUTTONS, False)
        self.combo = False
        self.moved = False      # Hebel bewegt, waehrend SELECT gehalten wurde
        self.active = {}        # Taste -> was sie ausgeloest hat
        self.release_at = None

    def notch(self, n, now):
        self.moved = self.prev["SELECT"]
        self.out.notch(n, now)

    def update(self, now_state, now):
        for name in ("SELECT", "A", "B", "C", "START"):
            down, was = now_state[name], self.prev[name]
            if down == was:
                continue
            if name == "SELECT":
                if down:
                    self.combo = self.moved = False
                    self.out.pause()
                    continue
                if self.moved:
                    self.out.resume()
                else:
                    self.out.paused = False
                if not self.combo and not self.moved:
                    self.out.button("SELECT", True)
                    self.release_at = now + self.TAP
            elif down:
                if now_state["SELECT"]:
                    self.combo = True
                    if name in self.PADS:
                        self.active[name] = "pad"
                        self.out.dpad(*self.PADS[name])
                else:
                    self.active[name] = "button"
                    self.out.button(name, True)
            else:
                kind = self.active.pop(name, None)
                if kind == "pad":
                    self.out.dpad(self.PADS[name][0], 0)
                elif kind == "button":
                    self.out.button(name, False)
        self.prev = dict(now_state)

    def tick(self, now):
        if self.release_at is not None and now >= self.release_at:
            self.out.button("SELECT", False)
            self.release_at = None
        return self.release_at is not None
