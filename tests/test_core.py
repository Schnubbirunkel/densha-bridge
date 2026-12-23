from densha_bridge.core import (BRAKE_BITS, POWER_BITS, BUTTONS, ButtonLayer, Decoder, KeyboardOut,
                                XboxOut, analyse_brake, analyse_power)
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


def test_first_lever_move_reaches_the_game():
    """1.0.0: vorher passierte bis zur ersten Notbremsung gar nichts."""
    game = Game("LS_UP", "LS_DOWN")
    out = XboxOut(game, "ls", "", -8, start=-8)
    settle(out)
    assert game.notch == -8
    out.notch(4, 0)
    t = settle(out)
    assert game.notch == 4 and not game.held
    out.notch(-3, t)
    settle(out, t)
    assert game.notch == -3


def test_emergency_recovers_lost_steps():
    game = Game("LS_UP", "LS_DOWN")
    out = XboxOut(game, "ls", "", -8, start=0)
    out.notch(3, 0)
    t = settle(out)
    game.notch = -1                     # das Spiel hat Schritte verschluckt
    out.notch(-9, t)
    t = settle(out, t)
    out.notch(2, t)
    settle(out, t)
    assert game.notch == 2


def test_emergency_button_is_sent_once():
    game, sent = Game("RT", "LT", 5), []
    press = game.set
    game.set = lambda name, down: (sent.append(name) if down else None, press(name, down))
    out = XboxOut(game, "trigger", "X", -8, start=0)
    out.notch(-9, 0)
    settle(out)
    assert sent[0] == "X" and sent.count("X") == 1 and game.notch == -8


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
