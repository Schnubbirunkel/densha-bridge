"""Zeichnet das Programmsymbol und macht die Bildschirmfotos fuer README und Release."""
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp()
root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root))

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QImage, QPainter, QPen
from PyQt6.QtWidgets import QApplication

from densha_bridge import gui

app = QApplication(sys.argv)
app.setStyle("Fusion")
app.setStyleSheet(gui.STYLE)

img = QImage(256, 256, QImage.Format.Format_ARGB32)
img.fill(Qt.GlobalColor.transparent)
p = QPainter(img)
p.setRenderHint(QPainter.RenderHint.Antialiasing)
p.setPen(Qt.PenStyle.NoPen)
p.setBrush(QColor(gui.PANEL))
p.drawRoundedRect(QRectF(8, 8, 240, 240), 48, 48)
for x, y, color in ((88, 92, gui.GREEN), (168, 156, gui.AMBER)):
    p.setPen(QPen(QColor(gui.LINE), 16, cap=Qt.PenCapStyle.RoundCap))
    p.drawLine(QPointF(x, 60), QPointF(x, 196))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(color))
    p.drawEllipse(QPointF(x, y), 27, 27)
p.end()
img.save(str(root / "packaging/densha-bridge.png"))
img.save(str(root / "packaging/densha-bridge.ico"))


class Demo:
    """Eingerichteter Controller auf P3, damit die Bilder etwas zeigen."""
    brake, power, notch, pending = 0, 3, 3, False


gui.backend.has_access = lambda mode: True
win = gui.Window(check_updates=False)
win.timer.stop()
win.engine.quit()
win.cfg["calibration"] = {"demo": 1}
win.engine.connected, win.engine.dec = True, Demo()
shots = root / "docs/screenshots"
for lang in ("de", "en"):
    win.change_lang(lang)
    app.processEvents()
    win.show()
    for i, mode in enumerate(win.home.radios):
        win.home.radios[mode].setChecked(True)
        win.home.poll()
        app.processEvents()
        win.grab().save(str(shots / f"{lang}_{i + 1}_{mode}.png"))
    for i, game in enumerate(("meitetsu", "jreast", "kyoto"), 5):
        win.home.games.setCurrentIndex(win.home.games.findData(game))
        win.home.poll()
        app.processEvents()
        win.grab().save(str(shots / f"{lang}_{i}_{game}.png"))
    win.home.games.setCurrentIndex(0)
    win.setCurrentWidget(win.wizard)
    win.wizard.snaps = {("brake", 2): {}}
    win.engine.raw = {"K1": 1}
    win.engine.raw_since = 0
    win.wizard.go(4)
    app.processEvents()
    win.grab().save(str(shots / f"{lang}_4_setup.png"))
