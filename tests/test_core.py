import math
from itertools import combinations, permutations, product

import pytest

from densha_bridge.core import (BRAKE_BITS, POWER_BITS, BUTTONS, ButtonLayer, Decoder, JrEastOut,
                                KeyboardOut, KyotoOut, KyotoStickOut, MeitetsuOut, XboxOut, analyse_brake, analyse_power)
from densha_bridge.updater import ASSET, parse_release

LINES = {1: "K1", 2: "K2", 4: "K3", 8: "K4"}


def raw(brake, power):
    s = {c: 1 for b, c in LINES.items() if BRAKE_BITS[brake] & b}
    s.update({c: 1 for c, on in zip(("K5", "K6", "K7"), POWER_BITS[power]) if on})
    return s


def test_calibration_and_every_notch():
    cal = {"brake": analyse_brake([raw(n, 0) for n in range(10)]),
           "power": analyse_power([raw(0, n) for n in range(6)]), "buttons": {}}
    for brake, power, want in [(n, 0, -n) for n in range(10)] + [(0, n, n) for n in range(6)]:
        d = Decoder(cal)
        for t in range(20):
            d.update(raw(brake, power), t * 0.02)
        assert d.notch == want


def power_cal(kind):
    if kind == "buttons":
        return {"kind": "buttons", "tri": "K5", "left": "K6", "right": "K7"}
    return {"kind": "axis", "tri": "K5", "axis": "A0", "left": -1, "right": 1, "neutral": kind}


def power_raw(kind, lines):
    tri, left, right = lines
    s = {**raw(0, 0), "K5": tri, "K6": left, "K7": right}
    if kind != "buttons":               # Steuerkreuz als Achse: links+rechts geht nicht
        both = -1 if kind == "left" else 0
        s["A0"] = both if left and right else right - left
    return s


def test_without_smoothing_the_power_lever_is_quick():
    d = Decoder({"brake": {str(k): v for k, v in LINES.items()}, "power": power_cal("buttons")})
    d.smooth = False
    for t, n in ((0, 0), (0.04, 0), (0.05, 2), (0.09, 2)):
        d.update(raw(0, n), t)
    assert d.power == 2


def test_worn_power_contacts_do_not_show_false_notches():
    """Zwischen zwei Rasten schalten die drei Kontakte einzeln, in beliebiger Reihenfolge."""
    for kind, a, step in product(("buttons", "idle"), range(6), (-1, 1)):
        b = a + step
        if not 0 <= b <= 5:
            continue
        changes = [i for i in range(3) if POWER_BITS[a][i] != POWER_BITS[b][i]]
        for order, gap in product(permutations(changes), (0.02, 0.05, 0.08)):
            d = Decoder({"brake": {str(k): v for k, v in LINES.items()}, "power": power_cal(kind)})
            lines, now, seen = list(POWER_BITS[a]), 0.0, []

            def wait(seconds):
                nonlocal now
                for _ in range(round(seconds / 0.005)):
                    d.update(power_raw(kind, lines), now)
                    now += 0.005
                    if d.power is not None and seen[-1:] != [d.power]:
                        seen.append(d.power)
            wait(0.5)
            for i in order:
                lines[i] ^= 1
                wait(gap)
            wait(0.4)
            assert seen == [a, b], (kind, order, gap)


def play_power(steps, smooth=False, kind="idle"):
    """[(Leitungen, Sekunden)] -> [(uebernommene Fahrstufe, Zeitpunkt)]"""
    d = Decoder({"brake": {str(k): v for k, v in LINES.items()}, "power": power_cal(kind)})
    d.smooth = smooth
    now, seen = 0.0, []
    for lines, seconds in steps:
        for _ in range(round(seconds / 0.004)):
            d.update(power_raw(kind, lines), now)
            now += 0.004
            if d.power is not None and (not seen or seen[-1][0] != d.power):
                seen.append((d.power, now))
    return seen


def test_triangle_alone_between_notches_is_not_p5():
    """Aus Svens Video: zwischen P1 und P2 blieb bis zu 0,3 s nur Dreieck uebrig."""
    tri = (1, 0, 0)
    for smooth, kind in product((False, True), ("buttons", "idle", "left")):
        for a, b in ((1, 2), (2, 1), (1, 0), (3, 4), (3, 2), (1, 3)):
            way = [(POWER_BITS[n], 0.3) for n in range(a + 1)]
            seen = play_power(way + [(tri, 0.1 if a == 3 else 0.35), (POWER_BITS[b], 0.6)], smooth, kind)
            assert [n for n, _ in seen] == [*range(a + 1), b], (smooth, kind, a, b)


def test_real_p5_stays_quick():
    """P4 war nur einen Report lang zu sehen, trotzdem gilt P5 sofort."""
    way = [(POWER_BITS[0], 0.3)] + [(POWER_BITS[n], 0.016) for n in range(1, 5)]
    start = sum(t for _, t in way)
    n, when = play_power(way + [(POWER_BITS[5], 0.5)])[-1]
    assert n == 5 and when - start < 0.05


def test_quick_moves_to_p5_never_hang():
    """Schnelle Zuege, bei denen der Adapter einzelne Rasten gar nicht meldet."""
    for start, speed in product(range(5), (0.008, 0.016, 0.05, 0.1)):
        between = range(start + 1, 5)
        for size in range(len(between) + 1):
            for seen in combinations(between, size):
                way = [(POWER_BITS[n], 0.3) for n in range(start + 1)]
                way += [(POWER_BITS[n], speed) for n in seen]
                begin = sum(t for _, t in way)
                n, when = play_power(way + [(POWER_BITS[5], 0.6)])[-1]
                last = start            # so weit ist der Weg Raste fuer Raste belegt
                for k in seen:
                    last = k if k == last + 1 else last
                limit = 0.05 if last == 4 else 0.14 if last == 3 else 0.42
                assert n == 5 and when - begin <= limit, (start, seen, speed)


class Game:
    """Zaehlt mit wie das Spiel: ein Druck = eine Stufe, von B8 bis P5."""
    def __init__(self, up, down, notch=-8):
        self.up, self.down, self.notch, self.held = up, down, notch, set()

    def set(self, name, down):
        if down:
            self.held.add(name)
            step = (name == self.up) - (name == self.down)
            self.notch = min(5, max(-8, self.notch + step))
        else:
            self.held.discard(name)

    def dpad(self, axis, value):
        self.pad = (axis, value)

    def close(self):
        pass


def settle(out, t=0.0):
    while out.tick(t):
        t += 0.005
    return t


def record(game):
    sent, press = [], game.set
    game.set = lambda name, down: (sent.append(name) if down else None, press(name, down))
    return sent


def test_run_starts_at_b8_without_a_single_brake_step():
    """Kein Abgleich ueber Notbremse oder Bremsschritte: das kostet im Spiel die Fahrt."""
    game = Game("RT", "LT")
    sent = record(game)
    out = XboxOut(game, "trigger", "X", -8, start=-8)
    settle(out)
    assert not sent
    out.notch(4, 0)
    t = settle(out)
    assert game.notch == 4 and set(sent) == {"RT"} and not game.held
    out.notch(-3, t)
    settle(out, t)
    assert game.notch == -3 and "X" not in sent


def test_next_run_after_lever_on_b8():
    game = Game("RT", "LT")
    out = XboxOut(game, "trigger", "X", -8, start=0)
    out.notch(2, 0)
    t = settle(out)
    out.notch(-8, t)
    t = settle(out, t)
    game.notch = -8                     # neue Fahrt
    out.notch(1, t)
    settle(out, t)
    assert game.notch == 1


def test_full_power_recovers_lost_steps():
    game = Game("RT", "LT")
    out = XboxOut(game, "trigger", "X", -8, start=0)
    out.notch(3, 0)
    t = settle(out)
    game.notch = 1                      # das Spiel hat Schritte verschluckt
    out.notch(5, t)
    t = settle(out, t)
    assert game.notch == 5
    out.notch(-2, t)
    settle(out, t)
    assert game.notch == -2


def test_select_and_lever_adjusts_without_touching_the_game():
    game = Game("RT", "LT")
    sent = record(game)
    out = XboxOut(game, "trigger", "X", -8, start=0)
    layer, idle = ButtonLayer(out), dict.fromkeys(BUTTONS, False)
    layer.notch(3, 0)
    t = settle(out)
    game.notch = 0
    sent.clear()
    layer.update({**idle, "SELECT": True}, t)
    for n in (2, 1, -9, 0):
        layer.notch(n, t)
        t = settle(out, t)
    layer.update(idle, t)
    layer.tick(t + 1)
    settle(out, t)
    assert not sent and game.notch == 0
    layer.notch(2, t)
    settle(out, t)
    assert game.notch == 2


class Meitetsu:
    """Das Spiel laut seiner Steuerungsanzeige: P5..N..B7, Notbremse nur durch langes Y ab B7."""
    def __init__(self, notch=-7):
        self.notch, self.now, self.since, self.sent, self.seen = notch, 0.0, None, [], []

    def set(self, name, down):
        if name == "Y":
            self.since = self.now if down else None
        if not down:
            return
        self.sent.append(name)
        if name == "Y" and self.notch > -7:
            self.notch -= 1
            self.since = None
        elif name == "A":
            self.notch = min(5, self.notch + 1)
            if self.notch == -8:
                self.notch = -7
        elif name == "X":
            self.notch = 0
        elif name == "B" and self.notch:
            self.notch = 5 if self.notch > 0 else -7
        self.seen.append(self.notch)

    def dpad(self, axis, value):
        pass

    def run(self, out, seconds=3):
        for _ in range(int(seconds / 0.005)):
            out.tick(self.now)
            self.now += 0.005
            if self.since is not None and self.now - self.since > 0.5 and self.notch == -7:
                self.notch = -9


def test_meitetsu_every_change_from_every_start():
    game_notch = lambda n: -7 if n == -8 else n
    for real in (*range(-7, 6), -9):
        for first in range(-9, 6):
            for second in range(-9, 6):
                game = Meitetsu(real)
                out = MeitetsuOut(game, -8)
                game.run(out, 0.3)
                assert not game.sent            # ohne Hebelzug passiert nichts
                for n in (first, second):
                    out.notch(n, game.now)
                    game.run(out)
                    assert game.notch == game_notch(n), (real, first, second)


def test_meitetsu_sync_on_b7_never_releases_the_brake():
    game = Meitetsu(-7)
    out = MeitetsuOut(game, -8)
    out.notch(-7, 0)
    game.run(out)
    assert max(game.seen) == -6 and game.notch == -7 and "X" not in game.sent


def test_meitetsu_recovers_after_menu_buttons_and_select():
    game, idle = Meitetsu(-7), dict.fromkeys(BUTTONS, False)
    out = MeitetsuOut(game, 0)
    layer = ButtonLayer(out)
    layer.notch(3, 0)
    game.run(out)
    for name in ("A", "B"):
        layer.update({**idle, name: True}, game.now)
        layer.update(idle, game.now)
        layer.notch(-2, game.now)
        game.run(out)
        assert game.notch == -2
    sent = len(game.sent)
    layer.update({**idle, "SELECT": True}, game.now)
    layer.notch(4, game.now)
    game.run(out)
    layer.update(idle, game.now)
    assert len(game.sent) == sent
    layer.notch(5, game.now)
    game.run(out)
    assert game.notch == 5
    layer.update({**idle, "C": True}, game.now)
    assert game.sent[-1] == "LB"


class JrEast:
    """Das Spiel laut Handbuch. layout: US-Lage der Taste -> Buchstabe, den das Spiel sieht."""
    ONE = {"Q": ("h", -1), "Z": ("h", 1), "S": ("h", 0), "1": ("h", -9)}
    TWO = {"DOT": ("b", -1), "COMMA": ("b", 1), "M": ("b", 0), "/": ("b", -9),
           "Z": ("p", 1), "A": ("p", -1), "S": ("p", 0)}
    LAYOUT = {"qwerty": {"SLASH": "/"}, "qwertz": {"Y": "Z", "Z": "Y", "BACKSLASH": "/"}}

    def __init__(self, levers, layout, brakes, start):
        self.keys, self.layout = (self.ONE, self.TWO)[levers - 1], self.LAYOUT[layout]
        self.pos, self.bottom, self.now, self.sent = dict(start), -brakes, 0.0, []

    def set(self, name, down):
        if down:
            self.sent.append(name)
            lever, move = self.keys[self.layout.get(name, name)]
            n = self.pos[lever]
            if move in (0, -9):
                self.pos[lever] = move
            elif n == -9:
                self.pos[lever] = self.bottom if move > 0 else -9
            else:
                self.pos[lever] = max(self.bottom, min(5, n + move))

    def run(self, out):
        for _ in range(600):
            out.tick(self.now)
            self.now += 0.005


@pytest.mark.parametrize("layout", ["qwerty", "qwertz"])
@pytest.mark.parametrize("brakes", [7, 8])
def test_jreast_one_lever(layout, brakes):
    cfg = {"levers": 1, "brakes": brakes, "layout": layout}
    shown = lambda n: n if n == -9 else max(n, -brakes)
    for first in range(-9, 6):
        for second in range(-9, 6):
            game = JrEast(1, layout, brakes, {"h": -4})
            out = JrEastOut(game, cfg)
            game.run(out)
            assert not game.sent                # ohne Hebelzug passiert nichts
            for n in (first, second):
                out.notch(n, game.now)
                game.run(out)
                assert game.pos["h"] == shown(n), (first, second)


@pytest.mark.parametrize("layout", ["qwerty", "qwertz"])
def test_jreast_two_levers_move_independently(layout):
    game = JrEast(2, layout, 8, {"b": -9, "p": 3})
    out = JrEastOut(game, {"levers": 2, "brakes": 8, "layout": layout})
    for brake, power in ((8, 0), (3, 0), (3, 4), (0, 4), (0, 2), (9, 2), (7, 0), (0, 5)):
        out.notch((brake, power), game.now)
        game.run(out)
        assert game.pos == {"b": -brake, "p": power}


def test_jreast_syncs_after_select():
    game, idle = JrEast(1, "qwerty", 8, {"h": 0}), dict.fromkeys(BUTTONS, False)
    out = JrEastOut(game, {"levers": 1, "brakes": 8, "layout": "qwerty"})
    layer = ButtonLayer(out)
    layer.notch(-2, 0)
    game.run(out)
    layer.update({**idle, "SELECT": True}, game.now)
    sent = len(game.sent)
    layer.notch(-6, game.now)
    game.run(out)
    layer.update(idle, game.now)
    game.run(out)
    assert len(game.sent) == sent
    game.pos["h"] = 3                           # im Menue verstellt
    layer.notch(-5, game.now)
    game.run(out)
    assert game.pos["h"] == -5


class Kyoto:
    """Das Spiel laut seiner Steuerungsanzeige (TYPE-A). Die Sticks zaehlen nach ihrem Winkel,
    losgelassen bleibt die Stufe stehen (Keep) oder geht auf 0. Aus der Notbremse fuehrt nur Loesen."""
    def __init__(self, brake, power, keep):
        self.brake, self.power, self.keep, self.now = brake, power, keep, 0.0
        self.sent, self.seen, self.down = [], [], set()

    def set(self, name, down):
        (self.down.add if down else self.down.discard)(name)
        if down:
            self.sent.append(name)
            if self.brake != 8 or name == "UP":
                self.brake = {"LEFT": max(0, self.brake - 1), "RIGHT": min(8, self.brake + 1),
                              "UP": 0}.get(name, self.brake)
            self.power = {"X": min(4, self.power + 1), "D": max(-5, self.power - 1),
                          "S": 0}.get(name, self.power)
            self.seen.append((self.brake, self.power))

    def stick(self, side, x, y):
        self.sent.append(side)
        if not (x or y):
            n = None if self.keep else 0
        else:
            angle = math.degrees(math.atan2(y, x))
            if side == "L":         # 45 = 0, dann im Uhrzeigersinn je 40 Grad eine Stufe
                assert -115 < angle < 50, angle
                n = 0 if angle > 45 else math.ceil((45 - angle) / 40)
            else:                   # 178 = geloest, dann gegen den Uhrzeigersinn je 22,3 Grad
                angle = (angle - 100) % 360 + 100
                assert 150 < angle < 390, angle
                n = max(0, min(8, math.ceil((angle - 178) / 22.3)))
        if n is not None:
            setattr(self, "power" if side == "L" else "brake", n)
        self.seen.append((self.brake, self.power))

    def dpad(self, axis, value):
        self.sent.append(axis)

    def run(self, out):
        for _ in range(400):
            out.tick(self.now)
            self.now += 0.005


@pytest.mark.parametrize("keep,kind", [(True, KyotoOut), (True, KyotoStickOut),
                                       (False, KyotoStickOut)])
def test_kyoto_every_change_from_every_start(keep, kind):
    shown = lambda b, p: ({9: 8, 8: 7}.get(b, b), min(p, 4))
    lever = [(b, 0) for b in range(10)] + [(0, p) for p in range(1, 6)] + [(3, 2), (9, 5)]
    for real in ((0, 0), (7, 0), (8, 0), (4, 3)):
        for first in lever:
            for second in lever:
                game = Kyoto(*real, keep)
                out = kind(game)
                game.run(out)
                assert not game.sent            # ohne Hebelzug passiert nichts
                for n in (first, second):
                    out.notch(n, game.now)
                    game.run(out)
                    if n[0] == 9 and kind is KyotoOut:      # gehalten, Fahren wartet so lange
                        assert game.brake == 8
                    else:
                        assert (game.brake, game.power) == shown(*n), (real, first, second)


def test_kyoto_brake_stick_moves_without_detours():
    game = Kyoto(0, 0, True)
    out = KyotoStickOut(game)
    for lever, path in ((5, [0, 1, 2, 3, 4, 5]), (9, [6, 7, 8]), (6, [7, 6])):
        game.seen.clear()
        out.notch((lever, 0), game.now)
        game.run(out)
        assert list(dict.fromkeys(b for b, _ in game.seen)) == path


def test_kyoto_keys_emergency_holds_the_brake():
    game = Kyoto(5, 0, True)
    out = KyotoOut(game)
    out.notch((9, 0), 0)
    game.run(out)
    assert min(b for b, _ in game.seen) >= 5 and game.brake == 8 and "RIGHT" in game.down
    out.notch((8, 0), game.now)
    game.run(out)
    assert game.brake == 7 and not game.down


def test_kyoto_never_reaches_the_electric_brake():
    game = Kyoto(0, 3, True)
    out = KyotoOut(game)
    for power in (4, 1, 0, 2, 0):
        out.notch((0, power), game.now)
        game.run(out)
    assert min(p for _, p in game.seen) == 0


def test_kyoto_menu_arrows_send_nothing_else_and_next_move_syncs():
    game, idle = Kyoto(0, 0, True), dict.fromkeys(BUTTONS, False)
    out = KyotoOut(game)
    layer = ButtonLayer(out)
    layer.notch((3, 0), 0)
    game.run(out)
    sent = len(game.sent)
    layer.update({**idle, "SELECT": True}, game.now)
    layer.update({**idle, "SELECT": True, "C": True}, game.now)
    layer.update(idle, game.now)
    game.run(out)
    assert game.sent[sent:] == ["RIGHT"] and game.brake == 4
    layer.notch((5, 0), game.now)
    game.run(out)
    assert (game.brake, game.power) == (5, 0)
    layer.update({**idle, "A": True}, game.now)
    layer.update({**idle, "C": True}, game.now)
    assert game.sent[-2:] == ["ENTER", "W"] and game.brake == 5


def test_select_alone_still_works():
    game = Game("RT", "LT")
    sent = record(game)
    layer, idle = ButtonLayer(XboxOut(game, "trigger", "X", -8, start=0)), dict.fromkeys(BUTTONS, False)
    layer.update({**idle, "SELECT": True}, 0)
    layer.update(idle, 0.1)
    assert sent == ["BACK"]


def test_emergency_button_is_sent_once():
    game = Game("RT", "LT", 5)
    sent = record(game)
    out = XboxOut(game, "trigger", "X", -8, start=0)
    out.notch(-9, 0)
    settle(out)
    assert sent == ["X"]


def test_rebind_while_running():
    game = Game("RB", "LB")
    out = XboxOut(game, "ls", "", -8, start=0)
    out.notch(1, 0)
    out.tick(0)
    assert game.held
    out.rebind("RB", "LB", "")
    assert not game.held
    out.notch(4, 1)
    settle(out, 1)
    assert game.notch == 4


def test_menu_layer_and_keyboard():
    game = Game("W", "S")
    keys = {"hoch": "W", "runter": "S", "notbremse": "", "A": "H", "B": "SPACE", "C": "",
            "START": "ESC", "SELECT": "R"}
    layer = ButtonLayer(KeyboardOut(game, keys, -8))
    idle = dict.fromkeys(BUTTONS, False)
    layer.update({**idle, "B": True}, 0)
    assert game.held == {"SPACE"}
    layer.update({**idle, "C": True}, 0)        # nicht belegt
    layer.update(idle, 0)
    layer.update({**idle, "SELECT": True}, 0)
    layer.update({**idle, "SELECT": True, "B": True}, 0)
    assert game.held == {"DOWN"}


def test_update_choice():
    data = {"tag_name": "v1.10.0", "assets": [
        {"name": ASSET, "browser_download_url": "u", "digest": "sha256:ab"}]}
    assert parse_release(data, "1.9.3") == {"version": "1.10.0", "url": "u", "sha256": "ab"}
    assert parse_release(data, "1.10.0") is None
    assert parse_release({"tag_name": "v2.0.0", "assets": []}, "1.0.0") is None
