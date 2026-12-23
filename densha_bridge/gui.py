"""Fenster, Einrichtungsassistent und Update-Hinweis."""
import copy
import json
import os
import subprocess
import sys
import threading
import time
import traceback

from PyQt6.QtCore import QLocale, QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QIcon, QPainter, QPen
from PyQt6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QMessageBox,
    QProgressBar, QPushButton, QRadioButton, QStackedWidget, QVBoxLayout, QWidget)

from . import updater
from .core import (BUTTONS, XBOX_EB, CalibrationError, JrEastOut, KyotoOut, MeitetsuOut,
                   StepOut, analyse_brake, analyse_power, notch_name)
from .engine import Engine, backend
from .i18n import LANGS, T, set_lang
from .util import CONFIG, ICON, VERSION, WINDOWS, clean_env, load_config, save_config

# Spielprofile: Name und Steam-Nummer. Retro Rail merkt sich den gewaehlten Modus samt
# Einstellungen, die anderen Spiele haben genau einen.
GAMES = {"retro": ("Retro Rail: Japan!", 2951440),
         "meitetsu": ("Japanese Rail Sim: MEITETSU Line", 2281540),
         "jreast": ("JR EAST Train Simulator", 2111630),
         "kyoto": ("Japanese Rail Sim: Journey to Kyoto", 1761290)}

DEFAULTS = {
    "game": "retro", "smooth": {"retro": False, "meitetsu": True, "jreast": True, "kyoto": True},
    "kyoto": {"brake": "stick"}, "jreast": {"levers": 1, "brakes": 8, "layout": "qwerty"}, "mode": backend.DEFAULT_MODE, "bottom": -8, "xbox_lever": "trigger", "xbox_eb": "X",
    "keys": {"hoch": "W", "runter": "S", "notbremse": "", "A": "H", "B": "SPACE", "C": "ENTER",
             "START": "ESC", "SELECT": "R"}}

BG, PANEL, LINE, TEXT, MUTED = "#1b211f", "#262e2b", "#3b4642", "#eef2ef", "#a3b0aa"
GREEN, AMBER, RED = "#9bd24a", "#f2b134", "#ef5b4c"

STYLE = f"""
QWidget {{ background: {BG}; color: {TEXT}; font-size: 15px; }}
QFrame#panel {{ background: {PANEL}; border: 1px solid {LINE}; border-radius: 10px; }}
QFrame#panel QLabel, QFrame#panel QRadioButton, QFrame#panel QCheckBox {{ background: transparent; }}
QLabel#title {{ font-size: 24px; font-weight: 700; }}
QLabel#big {{ font-size: 28px; font-weight: 700; }}
QLabel#muted {{ color: {MUTED}; }}
QPushButton {{ background: {LINE}; border: none; border-radius: 8px; padding: 10px 18px; }}
QPushButton:hover {{ background: #4a5752; }}
QPushButton:focus {{ outline: none; border: 2px solid {GREEN}; padding: 8px 16px; }}
QPushButton:disabled {{ background: #2b3330; color: #6f7b76; }}
QPushButton#main {{ background: {GREEN}; color: #142006; font-weight: 700; font-size: 17px; padding: 14px 24px; }}
QPushButton#main:hover {{ background: #afe262; }}
QPushButton#main:disabled {{ background: #34402b; color: #7f8b73; }}
QPushButton#stop {{ background: {RED}; color: #26060a; font-weight: 700; font-size: 17px; padding: 14px 24px; }}
QRadioButton::indicator, QCheckBox::indicator {{ width: 16px; height: 16px; border: 2px solid {MUTED}; background: {BG}; }}
QRadioButton::indicator {{ border-radius: 10px; }}
QCheckBox::indicator {{ border-radius: 4px; }}
QRadioButton::indicator:checked, QCheckBox::indicator:checked {{ background: {GREEN}; border-color: {GREEN}; }}
QComboBox {{ background: {LINE}; border-radius: 6px; padding: 5px 10px; }}
QComboBox QAbstractItemView {{ background: {PANEL}; selection-background-color: {LINE}; }}
QProgressBar {{ background: {LINE}; border: none; border-radius: 4px; height: 8px; }}
QProgressBar::chunk {{ background: {GREEN}; border-radius: 4px; }}
"""


def label(text="", name=None):
    w = QLabel(text)
    w.setWordWrap(True)
    if name:
        w.setObjectName(name)
    return w


def button(text, slot, name=None):
    b = QPushButton(text)
    b.clicked.connect(lambda: slot())
    if name:
        b.setObjectName(name)
    return b


def panel(layout):
    f = QFrame()
    f.setObjectName("panel")
    f.setLayout(layout)
    layout.setContentsMargins(18, 16, 18, 16)
    return f


class LeverView(QWidget):
    """Beide Hebel: aktuelle Raste gefuellt, Zielstellung (Assistent) umrandet."""

    def __init__(self):
        super().__init__()
        self.setMinimumSize(300, 330)
        self.cur = {"brake": None, "power": None}
        self.goal = {"brake": None, "power": None}

    def show_state(self, brake=None, power=None, goal_brake=None, goal_power=None):
        cur, goal = {"brake": brake, "power": power}, {"brake": goal_brake, "power": goal_power}
        if (cur, goal) != (self.cur, self.goal):
            self.cur, self.goal = cur, goal
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor(PANEL))
        half = self.width() / 2
        self._column(p, 0, half, T("Fahrhebel"), "power", ["N", "P1", "P2", "P3", "P4", "P5"], GREEN)
        self._column(p, half, half, T("Bremshebel"), "brake",
                     [T("Gelöst")] + [f"B{n}" for n in range(1, 9)] + [T("Notbremse")], AMBER)

    def _column(self, p, x, w, title, key, names, color):
        font = QFont(self.font())
        font.setPixelSize(15)
        font.setBold(True)
        p.setFont(font)
        p.setPen(QColor(TEXT))
        p.drawText(QRectF(x, 0, w, 26), Qt.AlignmentFlag.AlignCenter, title)
        step = (self.height() - 34) / 10
        track = x + w * 0.3
        p.setPen(QPen(QColor(LINE), 6, cap=Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(track, 34 + step / 2), QPointF(track, 34 + step * (len(names) - 0.5)))
        for i, name in enumerate(names):
            y = 34 + step * (i + 0.5)
            here, goal = self.cur[key] == i, self.goal[key] == i
            tone = QColor(RED if key == "brake" and i == 9 else color)
            p.setPen(QPen(tone if here or goal else QColor(LINE), 3))
            p.setBrush(tone if here else QColor(PANEL))
            r = 11 if here or goal else 6
            p.drawEllipse(QPointF(track, y), r, r)
            font.setBold(here or goal)
            p.setFont(font)
            p.setPen(QColor(TEXT if here or goal else MUTED))
            p.drawText(QRectF(track + 22, y - 12, w * 0.7 - 22, 24),
                       Qt.AlignmentFlag.AlignVCenter, name)


class Wizard(QWidget):
    """Fuehrt durch alle Stellungen. 'Weiter' geht erst, wenn sich wirklich etwas getan hat."""

    def __init__(self, engine, done, cancel):
        super().__init__()
        self.engine, self.done, self.cancel = engine, done, cancel
        self.steps = [("detect", None)] + [("brake", n) for n in range(10)] + \
                     [("power", n) for n in range(6)] + [("idle", None)] + \
                     [("button", n) for n in BUTTONS]
        self.head = label(T("Einrichtung"), "title")
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setMaximum(len(self.steps))
        self.text = label("", "big")
        self.hint = label("", "muted")
        self.status = label("")
        self.view = LeverView()
        self.next = button(T("Weiter"), self.on_next, "main")
        self.back = button(T("Zurück"), self.on_back)
        left = QVBoxLayout()
        left.addWidget(self.text)
        left.addWidget(self.hint)
        left.addStretch()
        left.addWidget(self.status)
        left.addWidget(self.next)
        body = QHBoxLayout()
        body.addLayout(left, 1)
        body.addSpacing(16)
        body.addWidget(self.view, 1)
        foot = QHBoxLayout()
        stop = button(T("Abbrechen"), self.cancel)
        for b in (stop, self.back):     # Leertaste/Enter darf nie versehentlich abbrechen
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        foot.addWidget(stop)
        foot.addStretch()
        foot.addWidget(self.back)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(14)
        lay.addWidget(self.head)
        lay.addWidget(self.bar)
        lay.addWidget(panel(body), 1)
        lay.addLayout(foot)

    def begin(self):
        self.snaps = {}
        self.wait_release = False
        self.engine.submit(self.engine.do_detect)
        self.engine.detecting = True
        self.go(0)

    def go(self, pos):
        self.pos = pos
        kind, n = self.steps[pos]
        self.bar.setValue(pos)
        goal = {}
        if kind == "detect":
            text = T("Drück ein paar Mal die Taste A am Controller")
            hint = T("Adapter in den PC, Controller in den Adapter. Bei zwei Buchsen ist egal, "
                     "welche du nimmst. Das Programm erkennt sie selbst.")
        elif kind == "brake":
            text = (T("Bremshebel lösen") if n == 0 else T("Bremshebel auf NOTBREMSE") if n == 9
                    else T("Bremshebel auf {stufe}", stufe=f"B{n}"))
            hint = (T("Beide Hebel in Grundstellung: Fahrhebel auf N, Bremse gelöst.") if n == 0
                    else T("Ganz bis zum Anschlag.") if n == 9 else
                    T("Eine Raste weiter, bis es klickt. Den Fahrhebel auf N lassen."))
            goal = {"goal_brake": n, "goal_power": 0}
        elif kind == "power":
            text = (T("Bremse wieder lösen") if n == 0 else
                    T("Fahrhebel auf {stufe}", stufe=f"P{n}"))
            hint = (T("Der Fahrhebel bleibt auf N.") if n == 0 else
                    T("Eine Raste weiter, bis es klickt. Die Bremse bleibt gelöst."))
            goal = {"goal_brake": 0, "goal_power": n}
        elif kind == "idle":
            text = T("Fahrhebel zurück auf N")
            hint = T("Jetzt kommen nur noch die fünf Tasten.")
            goal = {"goal_brake": 0, "goal_power": 0}
        else:
            text = T("Taste {taste} drücken und kurz halten", taste=n)
            hint = T("Geht automatisch weiter. Die Hebel nicht mehr bewegen.")
        self.text.setText(text)
        self.hint.setText(hint)
        self.view.show_state(**goal)
        self.next.setVisible(kind not in ("detect", "button"))
        self.back.setVisible(kind != "detect")
        if self.next.isVisible():
            self.next.setFocus()
        self.poll()

    def previous(self):
        return self.snaps.get(self.steps[self.pos - 1])

    def poll(self):
        kind, n = self.steps[self.pos]
        eng = self.engine
        if kind == "detect":
            if eng.connected and not eng.detecting:
                self.go(1)
            else:
                self.say(T("Warte auf den Controller ..."), MUTED)
            return
        if not eng.connected:
            self.next.setEnabled(False)
            self.say(T("Adapter getrennt. Bitte wieder einstecken."), RED)
            return
        raw, still = eng.raw, time.monotonic() - eng.raw_since
        if kind == "button":
            self.poll_button(n, raw, still)
            return
        ready = still > 0.25
        if (kind, n) != ("brake", 0) and raw == self.previous():
            ready = False
            self.say(T("Warte darauf, dass du den Hebel bewegst ..."), MUTED)
        elif not ready:
            self.say(T("Hebel bewegt sich ..."), MUTED)
        elif (kind, n) == ("power", 0) and raw != self.snaps[("brake", 0)] or \
                kind == "idle" and raw != self.snaps[("power", 0)]:
            self.say(T("Noch nicht ganz: Stehen wirklich beide Hebel in Grundstellung?"), AMBER)
        else:
            self.say(T("Bereit. Wenn die Stellung stimmt, auf Weiter klicken."), GREEN)
        self.next.setEnabled(ready)
        if ready and not self.next.hasFocus():
            self.next.setFocus()

    def poll_button(self, name, raw, still):
        idle = self.snaps[("idle", None)]
        if self.wait_release:
            if raw == idle:
                self.wait_release = False
            else:
                self.say(T("Erkannt. Jetzt loslassen."), GREEN)
            return
        new = [k for k in raw if k.startswith("K") and k not in idle]
        used = [self.snaps[s] for s in self.steps[:self.pos] if s[0] == "button"]
        if len(new) == 1 and new[0] in used:
            self.say(T("Diese Taste war schon dran. Bitte eine andere."), AMBER)
        elif len(new) > 1:
            self.say(T("Mehrere Tasten erkannt. Bitte nur eine drücken."), AMBER)
        elif len(new) == 1 and still > 0.15:
            self.snaps[("button", name)] = new[0]
            self.wait_release = True
            if self.pos + 1 < len(self.steps):
                self.go(self.pos + 1)
            else:
                self.finish()
        else:
            self.say(T("Warte auf die Taste ..."), MUTED)

    def say(self, text, color):
        self.status.setText(text)
        self.status.setStyleSheet(f"color: {color}; background: transparent;")

    def on_next(self):
        step = self.steps[self.pos]
        self.snaps[step] = dict(self.engine.raw)
        try:
            if step == ("brake", 9):
                self.brake = analyse_brake([self.snaps[("brake", i)] for i in range(10)])
            if step == ("power", 5):
                self.power = analyse_power([self.snaps[("power", i)] for i in range(6)])
        except CalibrationError as err:
            self.save_raw()
            QMessageBox.warning(self, T("Das hat nicht gepasst"), str(err))
            self.go(1)
            return
        self.go(self.pos + 1)

    def on_back(self):
        self.wait_release = False
        self.go(max(1, self.pos - 1))

    def save_raw(self):
        path = CONFIG.with_name("densha-bridge-fehler.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({f"{k}{'' if n is None else n}": v
                                    for (k, n), v in self.snaps.items()}, indent=1))

    def finish(self):
        self.done({"brake": self.brake, "power": self.power,
                   "buttons": {n: self.snaps[("button", n)] for n in BUTTONS}})


class Home(QWidget):
    KEYS = ["", *"ABCDEFGHIJKLMNOPQRSTUVWXYZ", *"1234567890", "SPACE", "ENTER", "ESC", "TAB",
            "BACKSPACE", "UP", "DOWN", "LEFT", "RIGHT", "LEFTSHIFT", "LEFTCTRL"]

    def __init__(self, win):
        super().__init__()
        self.win, self.engine = win, win.engine
        cfg = win.cfg
        self.view = LeverView()
        self.adapter = label()
        self.lamps = label("", "muted")
        self.setup = button("", win.start_wizard)
        left = QVBoxLayout()
        left.addWidget(self.adapter)
        left.addWidget(self.view, 1)
        left.addWidget(self.lamps)
        left.addWidget(self.setup)

        right = QVBoxLayout()
        self.games = QComboBox()
        for key, (name, _) in GAMES.items():
            self.games.addItem(name, key)
        self.games.setCurrentIndex(self.games.findData(cfg["game"]))
        self.games.currentIndexChanged.connect(self.change_game)
        right.addWidget(label(T("Spielprofil")))
        right.addWidget(self.games)
        self.ask_mode = label(T("Als was soll das Spiel ihn sehen?"))
        right.addWidget(self.ask_mode)
        names = {"zuiki": T("ZUIKI-Mascon (empfohlen)"),
                 "xbox": T("Xbox-Controller"), "tastatur": T("Tastatur")}
        self.radios = {}
        for mode in backend.MODES:
            r = self.radios[mode] = QRadioButton(names[mode])
            r.setChecked(cfg["mode"] == mode)
            r.toggled.connect(self.changed)
            right.addWidget(r)
        self.info = label("", "muted")
        right.addWidget(self.info)

        self.copy = button(T("Startoption kopieren"), self.copy_option)
        right.addWidget(self.copy)
        self.copy_reset = QTimer(self, singleShot=True)     # endet mit dem Fenster
        self.copy_reset.timeout.connect(lambda: self.copy.setText(T("Startoption kopieren")))

        self.lever = QComboBox()
        for key, text in (("trigger", "RT / LT"), ("dpad", T("Steuerkreuz hoch/runter")),
                          ("ls", T("Linker Stick hoch/runter")),
                          ("rs", T("Rechter Stick hoch/runter")), ("bumper", "RB / LB")):
            self.lever.addItem(text, key)
        self.eb = QComboBox()
        for key in XBOX_EB:
            self.eb.addItem(key or T("keine"), key)
        self.xbox_box = self.form([(T("Stufen schalten mit"), self.lever, cfg["xbox_lever"]),
                                   (T("Notbremse"), self.eb, cfg["xbox_eb"])], self.rebind)
        right.addWidget(self.xbox_box)

        self.combos, rows = {}, []
        for k, text in (("hoch", T("Stufe Richtung Fahren")), ("runter", T("Stufe Richtung Bremse")),
                        ("notbremse", T("Notbremse")), ("A", T("Taste A")), ("B", T("Taste B")),
                        ("C", T("Taste C")), ("START", "START"), ("SELECT", "SELECT")):
            c = self.combos[k] = QComboBox()
            for key in self.KEYS:
                c.addItem(key or T("keine"), key)
            rows.append((text, c, cfg["keys"].get(k, "")))
        self.key_box = self.form(rows, self.changed)
        right.addWidget(self.key_box)

        self.kyoto_brake = QComboBox()
        self.kyoto_brake.addItem(T("rechter Stick"), "stick")
        self.kyoto_brake.addItem(T("Knöpfe A, B, X"), "buttons")
        self.kyoto_box = self.form([(T("Bremse im Spiel über"), self.kyoto_brake,
                                     cfg["kyoto"]["brake"])], self.changed)
        right.addWidget(self.kyoto_box)

        jr = cfg["jreast"]
        self.jr_levers, self.jr_brakes, self.jr_layout = QComboBox(), QComboBox(), QComboBox()
        self.jr_levers.addItem(T("ein Hebel (z. B. E233)"), 1)
        self.jr_levers.addItem(T("zwei Hebel (z. B. 211)"), 2)
        for n in (8, 7):
            self.jr_brakes.addItem(f"B1 - B{n}", n)
        self.jr_layout.addItem(T("Deutsch (QWERTZ)"), "qwertz")
        self.jr_layout.addItem(T("Englisch (QWERTY)"), "qwerty")
        self.jr_box = self.form([(T("Zug im Spiel"), self.jr_levers, jr["levers"]),
                                 (T("Bremsstufen im Zug"), self.jr_brakes, jr["brakes"]),
                                 (T("Tastatur am PC"), self.jr_layout, jr["layout"])], self.changed)
        right.addWidget(self.jr_box)

        self.bottom = QCheckBox(T("Im Spiel führt „Stufe runter“\nvon B8 weiter in die Notbremse"))
        self.bottom.setChecked(cfg["bottom"] == -9)
        self.bottom.toggled.connect(self.changed)
        right.addWidget(self.bottom)
        self.smooth = QCheckBox(T("Fahrhebel glätten"))
        self.smooth.setToolTip(T("Hilft, wenn die Fahrstufe beim Bewegen kurz hin und her springt. "
                                 "Dafür kommt sie bis zu eine Zehntelsekunde später an."))
        self.smooth.setChecked(cfg["smooth"][cfg["game"]])
        self.smooth.toggled.connect(self.changed)
        right.addWidget(self.smooth)
        right.addStretch()
        self.perm = button(T("Zugriff einmalig freischalten"), win.fix_permission)
        right.addWidget(self.perm)
        self.status = label()
        right.addWidget(self.status)
        self.toggle = button("", self.on_toggle, "main")
        right.addWidget(self.toggle)
        self.game = button("", win.launch_game)
        right.addWidget(self.game)

        row = QHBoxLayout()
        row.setSpacing(16)
        row.addWidget(panel(left), 1)
        row.addWidget(panel(right), 1)

        self.update_text = label()
        self.update_go = button("", win.do_update, "main")
        bar = QHBoxLayout()
        bar.addWidget(self.update_text, 1)
        bar.addWidget(self.update_go)
        self.update_bar = panel(bar)
        self.update_bar.hide()

        head = QHBoxLayout()
        head.addWidget(label("Densha Bridge", "title"), 1)
        lang = QComboBox()
        for code, name in LANGS.items():
            lang.addItem(name, code)
        lang.setCurrentIndex(lang.findData(cfg["lang"]))
        lang.activated.connect(lambda i: win.change_lang(lang.itemData(i)))
        head.addWidget(lang)

        foot = QHBoxLayout()
        foot.addWidget(button(T("Hilfe"), win.help))
        foot.addStretch()
        version = QLabel(f"Version {VERSION}")
        version.setObjectName("muted")
        foot.addWidget(version)
        self.update_check = button(T("Nach Updates suchen"), lambda: win.check_update(True))
        foot.addWidget(self.update_check)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(14)
        lay.addLayout(head)
        lay.addWidget(self.update_bar)
        lay.addLayout(row, 1)
        lay.addLayout(foot)
        self.changed()

    @staticmethod
    def form(rows, slot):
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setVerticalSpacing(4)
        for i, (text, combo, value) in enumerate(rows):
            combo.setCurrentIndex(max(0, combo.findData(value)))
            combo.currentIndexChanged.connect(slot)
            grid.addWidget(label(text), i, 0)
            grid.addWidget(combo, i, 1)
        box = QWidget()
        box.setStyleSheet("background: transparent;")
        box.setLayout(grid)
        return box

    def mode(self):
        if self.games.currentData() != "retro":
            return self.games.currentData()
        return next(m for m, r in self.radios.items() if r.isChecked())

    def changed(self, *_):
        if not any(r.isChecked() for r in self.radios.values()):
            return
        mode, game = self.mode(), self.games.currentData()
        for w in (self.ask_mode, *self.radios.values()):
            w.setVisible(game == "retro")
        self.game.setText(T("{spiel} starten", spiel=GAMES[game][0]))
        self.key_box.setVisible(mode == "tastatur")
        self.xbox_box.setVisible(mode == "xbox")
        self.jr_box.setVisible(mode == "jreast")
        self.kyoto_box.setVisible(mode == "kyoto")
        self.copy.setVisible(mode == "zuiki")
        self.bottom.setVisible(mode in ("xbox", "tastatur"))
        self.info.setText({
            "zuiki": T("Jede Raste kommt genau so im Spiel an. Dafür in Steam unter Eigenschaften > "
                       "Allgemein > Startoptionen einmalig diese Zeile einfügen und Steam Input "
                       "deaktivieren:"),
            "xbox": T("Bewegt sich der Hebel im Spiel nicht, hier etwas anderes wählen. Das geht "
                      "auch, während das Spiel läuft."),
            "tastatur": T("Gleiche Tasten wählen wie im Spiel unter Options > Controls."),
            "meitetsu": T("Das Spiel sieht einen Xbox-Controller. Es kennt nur 7 Bremsstufen, B8 "
                          "wirkt deshalb wie B7.\n\nC = Hupe\nA = Bestätigen, B = Zurück: nur in "
                          "Menüs drücken, während der Fahrt verstellen sie die Stufe."),
            "kyoto": T("Das Spiel sieht einen Xbox-Controller. Es hat selbst zwei Hebel, jeder folgt "
                       "seinem. Dort gibt es 4 Fahrstufen und 7 Bremsstufen: P5 wirkt wie P4 und "
                       "B8 wie B7.\n\nC = Hupe\nA = Bestätigen, B = Zurück: nur in Menüs drücken, "
                       "während der Fahrt verstellen sie die Bremse."),
            "jreast": T("Das Spiel bekommt Tastendrücke, ein Treiber ist nicht nötig. Sein Fenster "
                        "muss dabei im Vordergrund sein.\n\nA = Bestätigen und Hupe\nB = "
                        "ATS bestätigen\nC = EB-Reset")}[mode])
        if game == "retro":         # die Wahl fuer Retro Rail merken, auch wenn ein anderes Spiel dran ist
            self.win.cfg["mode"] = mode
        self.engine.smooth = self.win.cfg["smooth"][game] = self.smooth.isChecked()
        self.win.cfg.update(game=game, bottom=-9 if self.bottom.isChecked() else -8,
                            xbox_lever=self.lever.currentData(), xbox_eb=self.eb.currentData(),
                            kyoto={"brake": self.kyoto_brake.currentData()},
                            jreast={"levers": self.jr_levers.currentData(),
                                    "brakes": self.jr_brakes.currentData(),
                                    "layout": self.jr_layout.currentData()},
                            keys={k: c.currentData() for k, c in self.combos.items()})
        save_config(self.win.cfg)

    def change_game(self, *_):
        self.engine.submit(self.engine.do_stop)     # verbunden waere sonst noch das alte Profil
        self.smooth.blockSignals(True)
        self.smooth.setChecked(self.win.cfg["smooth"][self.games.currentData()])
        self.smooth.blockSignals(False)
        self.changed()

    def rebind(self, *_):
        self.changed()
        self.engine.submit(self.engine.do_rebind, self.lever.currentData(), self.eb.currentData())

    def copy_option(self):
        QApplication.clipboard().setText(backend.STEAM_OPTION)
        self.copy.setText(T("Kopiert"))
        self.copy_reset.start(2000)

    def on_toggle(self):
        eng, cfg = self.engine, self.win.cfg
        if eng.mode:
            eng.submit(eng.do_stop)
            return
        if self.mode() == "tastatur" and not (cfg["keys"]["hoch"] and cfg["keys"]["runter"]):
            QMessageBox.warning(self, T("Tasten fehlen"), T("Bitte Tasten für beide Stufen wählen."))
            return
        eng.submit(eng.do_start, self.mode(), copy.deepcopy(cfg))

    def show_update(self, text, action=None):
        self.update_text.setText(text)
        self.update_go.setVisible(action is not None)
        self.update_go.setText(action or "")
        self.update_bar.setVisible(bool(text))

    def poll(self):
        eng = self.engine
        dec, out, mode = eng.dec, eng.out, eng.mode
        ok = eng.connected and dec is not None
        calibrated = self.win.cfg.get("calibration")
        if ok:
            color, text = GREEN, T("Controller verbunden")
        elif calibrated:
            color, text = RED, T("Adapter nicht gefunden")
        else:
            color, text = AMBER, T("Noch nicht eingerichtet")
        self.adapter.setText(f"<span style='color:{color}'>●</span> {text}")
        self.view.show_state(dec.brake if ok else None, dec.power if ok else None)
        held = [n for n, d in eng.pressed.items() if d]
        self.lamps.setText(T("Gedrückt:") + " " + (", ".join(held) or T("nichts")))
        self.setup.setText(T("Neu einrichten") if calibrated else T("Controller einrichten"))
        self.setup.setEnabled(not mode)
        access = backend.has_access(self.mode())
        self.perm.setVisible(not access)
        for w in (*self.radios.values(), self.key_box, self.jr_box, self.kyoto_box, self.bottom):
            w.setEnabled(not mode)
        name = "stop" if mode else "main"
        if self.toggle.objectName() != name:
            self.toggle.setObjectName(name)
            self.toggle.style().unpolish(self.toggle)
            self.toggle.style().polish(self.toggle)
        self.toggle.setText(T("Trennen") if mode else T("Verbinden"))
        self.toggle.setEnabled(bool(mode) or (ok and access))
        self.game.setEnabled(bool(mode))
        if mode:
            n = dec.notch if dec else None
            text, color = T("Läuft."), GREEN
            if n is not None:
                text += " " + T("Stufe:") + " " + notch_name(n)
            if isinstance(out, JrEastOut):
                text += "\n" + T("Stimmt die Stufe im Spiel nicht, beide Hebel kurz in "
                                 "Grundstellung bringen.")
            elif isinstance(out, (MeitetsuOut, KyotoOut)):
                text += "\n" + T("In Menüs die Hebel nicht bewegen, oder dabei SELECT halten: Sie "
                                 "drücken dort Tasten.")
            elif isinstance(out, StepOut):
                text += "\n" + T("Vor jeder Fahrt den Bremshebel auf B8 stellen, damit die Stufen "
                                 "stimmen. Nicht auf Notbremse.")
        elif not access:
            text, color = T("Linux muss einmal erlauben, dass das Programm einen Controller "
                            "nachbildet."), AMBER
        elif not calibrated:
            text, color = T("Zuerst links den Controller einrichten."), AMBER
        elif not ok:
            text, color = T("Bitte den Adapter einstecken."), AMBER
        else:
            text, color = T("Bereit. Erst verbinden, dann das Spiel starten."), TEXT
        self.status.setText(text)
        self.status.setStyleSheet(f"color: {color}; background: transparent;")


class Window(QStackedWidget):
    update_found = pyqtSignal(object, bool)     # Ergebnis oder Fehler, von Hand ausgeloest?
    update_progress = pyqtSignal(int)
    update_done = pyqtSignal(object)

    def __init__(self, check_updates=True):
        super().__init__()
        self.cfg = load_config()
        first_jr = "jreast" not in self.cfg
        for key, value in DEFAULTS.items():
            self.cfg.setdefault(key, copy.deepcopy(value))
        for game, on in DEFAULTS["smooth"].items():     # Spiele, die spaeter dazukamen
            self.cfg["smooth"].setdefault(game, on)
        if first_jr and QLocale.system().name()[:2] in ("de", "cs", "hu", "sk", "sl", "hr"):
            self.cfg["jreast"]["layout"] = "qwertz"
        self.cfg.setdefault("lang", "de" if QLocale.system().name().startswith("de") else "en")
        if self.cfg["game"] not in GAMES:
            self.cfg["game"] = "retro"
        if self.cfg["mode"] not in backend.MODES:
            self.cfg["mode"] = backend.DEFAULT_MODE
        set_lang(self.cfg["lang"])
        self.engine = Engine(self.cfg)
        self.release = None         # gefundenes Update
        self.installed = None       # eingespielte Datei, wartet auf Neustart
        self.busy = False
        self.setWindowTitle("Densha Bridge")
        self.resize(900, 720)
        self.build()
        self.engine.start()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(50)
        self.update_found.connect(self.on_update_found)
        self.update_progress.connect(
            lambda p: self.home.show_update(T("Update wird geladen ... {p} %", p=p)))
        self.update_done.connect(self.on_update_done)
        updater.cleanup()
        if check_updates:
            self.check_update(False)

    def build(self):
        while self.count():
            old = self.widget(0)
            self.removeWidget(old)
            old.deleteLater()
        self.home = Home(self)
        self.wizard = Wizard(self.engine, self.wizard_done, self.wizard_cancel)
        self.addWidget(self.home)
        self.addWidget(self.wizard)

    def change_lang(self, code):
        self.cfg["lang"] = code
        save_config(self.cfg)
        set_lang(code)
        QTimer.singleShot(0, self.rebuild)      # nicht aus dem Signal der alten Liste heraus

    def rebuild(self):
        self.build()
        self.show_release()

    def poll(self):
        self.currentWidget().poll()
        if self.engine.error:
            text, self.engine.error = self.engine.error, None
            QMessageBox.warning(self, "Densha Bridge", text)

    # --- Updates
    def check_update(self, manual):
        if self.busy:
            return
        self.home.update_check.setEnabled(False)

        def run():
            try:
                result = updater.check()
            except Exception as err:        # Netz, Zertifikat, Anfragelimit
                result = err
            self.update_found.emit(result, manual)
        threading.Thread(target=run, daemon=True).start()

    def on_update_found(self, result, manual):
        self.home.update_check.setEnabled(True)
        if isinstance(result, Exception):
            if manual:
                QMessageBox.warning(self, "Densha Bridge", T("Die Suche nach Updates hat nicht "
                                                             "geklappt.") + f"\n{result}")
            return
        if result:
            self.release = result
            self.show_release()
        elif manual:
            QMessageBox.information(self, "Densha Bridge",
                                    T("Du hast die neueste Version ({v}).", v=VERSION))

    def show_release(self):
        if self.installed:
            self.home.show_update(T("Update installiert."), T("Neu starten"))
        elif self.release:
            self.home.show_update(
                T("Version {v} ist da (installiert: {alt}).", v=self.release["version"], alt=VERSION),
                T("Aktualisieren") if updater.own_file() else T("Download-Seite öffnen"))

    def do_update(self):
        if self.installed:
            if self.engine.mode and not self.confirm_restart():
                return
            self.close()
            updater.restart(self.installed)
            return
        if not updater.own_file():
            self.open_url(updater.PAGE)
            return
        if self.busy:
            return
        self.busy = True
        self.update_progress.emit(0)

        def run():
            try:
                result = updater.install(self.release, self.update_progress.emit)
            except Exception as err:
                result = err
            self.update_done.emit(result)
        threading.Thread(target=run, daemon=True).start()

    def confirm_restart(self):
        """Beim Neustart verschwindet der nachgebildete Controller. MEITETSU erkennt im laufenden
        Spiel danach keinen neuen."""
        box = QMessageBox(QMessageBox.Icon.Warning, "Densha Bridge", T(
            "Läuft gerade ein Spiel? Dann erst speichern und beenden.\n\nBeim Neustart wird der "
            "Controller kurz getrennt, und das laufende Spiel erkennt ihn danach eventuell nicht "
            "mehr."), parent=self)
        go = box.addButton(T("Jetzt neu starten"), QMessageBox.ButtonRole.AcceptRole)
        later = box.addButton(T("Später"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(later)
        box.setEscapeButton(later)
        box.exec()
        return box.clickedButton() is go

    def on_update_done(self, result):
        self.busy = False
        if isinstance(result, Exception):
            QMessageBox.warning(self, "Densha Bridge", T("Das Update wurde nicht installiert. Die "
                                                         "alte Version läuft weiter.") + f"\n{result}")
        else:
            self.installed = result
        self.show_release()

    # --- Einrichtung
    def start_wizard(self):
        self.setCurrentWidget(self.wizard)
        self.wizard.begin()

    def wizard_done(self, cal):
        self.cfg.update(device=self.engine.device, calibration=cal)
        save_config(self.cfg)
        self.engine.submit(self.engine.do_use, self.cfg["device"], cal)
        self.setCurrentWidget(self.home)
        QMessageBox.information(self, T("Geschafft"), T(
            "Der Controller ist eingerichtet.\n\nBeweg beide Hebel und schau, ob die Anzeige "
            "links richtig mitgeht."))

    def wizard_cancel(self):
        self.engine.submit(self.engine.do_cancel, self.cfg.get("device"), self.cfg.get("calibration"))
        self.setCurrentWidget(self.home)

    def fix_permission(self):
        if not backend.fix_permission():
            QMessageBox.warning(self, T("Nicht freigeschaltet"),
                                T("Das hat nicht geklappt oder wurde abgebrochen."))
        elif not backend.has_access(self.home.mode()):
            QMessageBox.information(self, T("Fast fertig"), T("Bitte den PC einmal neu starten."))

    def open_url(self, url):
        try:
            if WINDOWS:
                os.startfile(url)
            else:
                subprocess.Popen(["xdg-open", url], env=clean_env())
        except OSError:
            QMessageBox.warning(self, "Densha Bridge", T("Das ließ sich nicht öffnen:") + f"\n{url}")

    def launch_game(self):
        self.open_url(f"steam://rungameid/{GAMES[self.cfg['game']][1]}")

    def help(self):
        if self.cfg["game"] == "kyoto":
            text = T("<b>Einmalig in Steam</b><br>Rechtsklick auf Japanese Rail Sim: Journey to Kyoto "
                     "&gt; Eigenschaften &gt; Controller &gt; Steam Input deaktivieren. Im Spiel muss "
                     "die Controller-Belegung auf TYPE-A stehen.<br><br>"
                     "<b>Spielen</b><br>1. Beide Hebel in Grundstellung<br>2. Verbinden<br>"
                     "3. Spiel starten<br>4. Der erste Hebelzug in der Fahrt gleicht die Stufen ab"
                     "<br>Dieses Fenster dabei offen lassen.<br><br>"
                     "<b>Tasten</b><br>A = Bestätigen, B = Zurück, C = Hupe, START = Pause, "
                     "SELECT = Führerstand. SELECT halten und A = hoch, B = runter, C = rechts. "
                     "Während der Fahrt nur C, START und SELECT drücken, der Rest verstellt die "
                     "Hebel im Spiel.<br><br>"
                     "<b>Stufen im Spiel verrutscht?</b><br>Beide Hebel in Grundstellung: Das löst "
                     "auch im Spiel die Bremse und stellt den Fahrhebel auf 0.")
            if WINDOWS:
                text += T("<br><br><b>Windows</b><br>Dieses Profil braucht den kostenlosen Treiber "
                          "ViGEmBus.")
            QMessageBox.information(self, T("Hilfe"), text)
            return
        if self.cfg["game"] == "jreast":
            text = T("<b>Spielen</b><br>1. Beide Hebel in Grundstellung<br>2. Auswählen, ob der Zug "
                     "im Spiel einen oder zwei Hebel hat<br>3. Verbinden<br>4. Spiel starten und in "
                     "sein Fenster klicken<br>Dieses Fenster dabei offen lassen.<br><br>"
                     "<b>Tasten</b><br>A = Bestätigen und Hupe, B = ATS bestätigen, C = EB-Reset, "
                     "START = Pause und Zurück, SELECT = Führerstand ein/aus. SELECT halten und "
                     "A = Pfeil hoch, B = Pfeil runter, C = Pfeil rechts. In der Fahrt schalten "
                     "Pfeil hoch und runter die Fahrtrichtung.<br><br>"
                     "<b>Stufen im Spiel verrutscht?</b><br>Beide Hebel in Grundstellung: Das setzt "
                     "auch das Spiel auf N.<br><br>"
                     "<b>Der Hebel geht nur in eine Richtung?</b><br>Unter „Tastatur am PC“ die andere "
                     "Belegung wählen.<br><br>"
                     "Die Baureihe 185 und der KiHa 54 haben eine eigene Steuerung und gehen noch nicht.")
            QMessageBox.information(self, T("Hilfe"), text)
            return
        text = T("<b>Einmalig in Steam</b><br>Rechtsklick auf Japanese Rail Sim: Operating the "
                 "MEITETSU Line &gt; Eigenschaften &gt; Controller &gt; Steam Input deaktivieren. "
                 "Eine Startoption ist nicht nötig.<br><br>"
                 "<b>Spielen</b><br>1. Beide Hebel in Grundstellung<br>2. Verbinden<br>"
                 "3. Spiel starten<br>4. Der erste Hebelzug in der Fahrt gleicht die Stufen ab"
                 "<br>Dieses Fenster dabei offen lassen.<br><br>"
                 "<b>Tasten</b><br>A = Bestätigen, B = Zurück, C = Hupe, START = Pause, "
                 "SELECT = Musik. SELECT halten und A = hoch, B = runter, C = rechts. "
                 "Während der Fahrt A und B nicht drücken, sie verstellen dort die Stufe.<br><br>"
                 "<b>Stufen im Spiel verrutscht?</b><br>Beide Hebel in Grundstellung: Das setzt auch "
                 "das Spiel auf N."
                 ) if self.cfg["game"] == "meitetsu" else T("<b>Einmalig in Steam</b><br>Rechtsklick auf Retro Rail: Japan! &gt; Eigenschaften "
                 "&gt; Controller &gt; Steam Input deaktivieren.<br><br>"
                 "<b>Spielen</b><br>1. Beide Hebel in Grundstellung<br>2. Verbinden<br>"
                 "3. Spiel starten<br>4. Vor jeder Fahrt den Bremshebel auf B8, der Fahrhebel bleibt auf N"
                 "<br>Dieses Fenster dabei offen lassen.<br><br>"
                 "<b>Menüs</b><br>SELECT halten und A = hoch, B = runter, C = rechts. "
                 "Maus und Tastatur gehen auch.<br><br>"
                 "<b>Stufen im Spiel verrutscht?</b> (nur Xbox und Tastatur)<br>SELECT "
                 "gedrückt halten, die Hebel auf die Stufe stellen, die das Spiel anzeigt, und "
                 "loslassen. Das Spiel bekommt davon nichts mit.")
        if WINDOWS:
            text += T("<br><br><b>Windows</b><br>Der Xbox-Modus braucht den kostenlosen Treiber "
                      "ViGEmBus. Der Tastatur-Modus braucht nichts. Fragt das Spiel nach der "
                      "Einrichtung eines Controllers, brich das ab: Es sieht dann den Adapter selbst.")
        QMessageBox.information(self, T("Hilfe"), text)

    def closeEvent(self, event):
        self.timer.stop()
        self.engine.quit()
        event.accept()


def report_crash(*exc):
    """Fehler in der Oberflaeche: melden statt abstuerzen (PyQt beendet sonst das Programm)."""
    text = "".join(traceback.format_exception(*exc))
    sys.stderr.write(text)
    for w in QApplication.topLevelWidgets():
        if isinstance(w, Window):
            w.engine.report(text)


def main():
    sys.excepthook = report_crash
    app = QApplication(sys.argv)
    app.setApplicationName("Densha Bridge")
    app.setDesktopFileName("densha-bridge")
    app.setWindowIcon(QIcon(str(ICON)))
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    smoke = "--smoke-test" in sys.argv      # fuer die CI: Fenster oeffnen und wieder beenden
    win = Window(check_updates=not smoke)
    win.show()
    if smoke:
        QTimer.singleShot(1500, win.close)
    sys.exit(app.exec())
