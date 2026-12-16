"""Small native Qt widgets for the monochrome desktop interface."""
from math import cos, sin, tau

from PySide6.QtCore import Qt, QPointF, QRectF, QTimer
from PySide6.QtGui import QPainter, QColor, QPen, QFontDatabase, QPolygonF, QStaticText
from PySide6.QtWidgets import (
    QFrame, QProgressBar, QDialog, QVBoxLayout, QLineEdit, QListWidget,
)

MONO = QFontDatabase.SystemFont.FixedFont


def style():
    family = QFontDatabase.systemFont(MONO).family()
    return """
* { color:#f2f1eb; font-size:14px; }
QWidget { background:transparent; }
QWidget#root, QDialog, QMessageBox { background:#090909; }
QLabel { background:transparent; }
#brand { font-size:17px; font-weight:800; letter-spacing:1px; }
#muted { color:#aaa9a4; font-size:12px; }
#title { font-size:19px; font-weight:700; }
#current { background:#0e0e0e; border:1px solid #30302e; border-radius:11px; }
#activeName { font-size:38px; font-weight:800; letter-spacing:-1px; }
#live { color:#bfe4bd; font-size:12px; font-weight:600; }
#status, #index, #updated, #tag, #key, #path, #amount, #compactValue, #command {
    font-family:"MONOSPACE"; font-size:12px;
}
#status { letter-spacing:1px; color:#bfbeb8; }
#index { background:#202020; border:1px solid #373737; color:#c1c0b9; border-radius:5px; }
#updated, #path { color:#aaa9a4; }
#tag { color:#e4d8bd; }
#row, #selected { background:#111; border:1px solid #292928; border-radius:9px; }
#selected { background:#151514; border-color:#51504c; }
#row:hover, #selected:hover { border:1px solid #777570; background:#191918; }
#name { font-size:16px; font-weight:650; }
QPushButton, QLineEdit, QMenu, QComboBox {
    border:1px solid #363635; background:#191918; border-radius:6px; padding:8px 13px;
}
QPushButton { font-weight:550; font-size:13px; }
QPushButton:hover, QMenu::item:selected, QComboBox:hover { background:#2b2b29; border-color:#77756f; }
QPushButton:pressed { background:#41413f; }
QPushButton#primary { color:#111; background:#e9e3d6; border:1px solid #e9e3d6; font-weight:650; }
QPushButton#primary:hover { background:white; border-color:white; }
QPushButton#primary:pressed { background:#c9c4ba; }
QPushButton:disabled, QPushButton#primary:disabled { background:#141414; color:#757572; border-color:#252524; }
QPushButton#quiet { color:#c7c6bf; background:transparent; border:1px solid transparent; padding:7px; }
QPushButton#quiet:hover, QPushButton#quiet:checked { background:#252524; color:white; }
QPushButton#key { padding:7px 10px; color:#dddcd6; background:#101010; border:1px dashed #53534e; }
QPushButton#key:hover, QPushButton#key:checked { color:#fff; background:#292927; border-color:#cccac5; }
QLineEdit { background:#101010; padding:8px 11px; selection-background-color:#44433f; }
QLineEdit:focus, QPushButton:focus, QPushButton#quiet:focus, QComboBox:focus { border:1px solid #c1bba8; }
QMenu { padding:5px; }
QMenu, QComboBox QAbstractItemView {background:#171716; selection-background-color:#464540;}
QTreeWidget, QListWidget { background:#101010; border:1px solid #323230; border-radius:7px; outline:0; }
QTreeWidget::item, QListWidget::item { padding:9px 5px; border-bottom:1px solid #242423; }
QTreeWidget::item:selected, QListWidget::item:selected { background:#393833; color:white; }
QTreeWidget::item:hover, QListWidget::item:hover { background:#292925; }
QHeaderView::section { padding:10px; background:#1e1e1d; color:#c8c7c1; border:none; }
QMenu::item { padding:8px 14px; border-radius:4px; }
QScrollArea { border:none; }
QScrollBar:vertical { width:6px; background:transparent; }
QScrollBar::handle:vertical { background:#4d4d49; min-height:30px; border-radius:3px; }
QScrollBar::handle:vertical:hover { background:#898882; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height:0; }
QToolTip { color:#efeee9; background:#1b1b1a; border:1px solid #484743; padding:6px; }
#divider { background:#292928; }
#notice { color:#f3be8a; font-size:13px; }
""".replace("MONOSPACE", family)


class Mark(QFrame):
    def __init__(self):
        super().__init__()
        self.setFixedSize(28, 26)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#f5f4ee"))
        for x in (0, 10):
            p.drawPolygon(QPolygonF([QPointF(x+a, b) for a,b in
                                     [(1,13),(10,4),(17,4),(8,13),(17,22),(10,22)]]))


class Banner(QFrame):
    """Text follows two crossing paths. Only short, user-triggered redraws."""
    def __init__(self, motion):
        super().__init__()
        self.setObjectName("current")
        self.motion = motion
        self.frame = 0
        self.phase = 0
        self.timer = QTimer(self)
        self.timer.setInterval(55)
        self.timer.timeout.connect(self.step)
        self.setMouseTracking(True)
        self.inside = False
        self.geometry_key = None
        self.digits = []
        self.dots = []
        self.shades = [QColor(v, v, v) for v in range(256)]
        self.font_digits = QFontDatabase.systemFont(MONO)
        self.font_digits.setPixelSize(9)
        self.symbols = [QStaticText(c) for c in "01010011:1010+00111010=-010101.001"]

    def set_motion(self, enabled):
        self.motion = enabled
        if not enabled:
            self.timer.stop()

    def pulse(self):
        if self.motion and self.isVisible() and not self.timer.isActive():
            self.frame = 0
            self.timer.start()

    def step(self):
        self.phase += 1
        self.frame += 1
        if self.frame >= 12:
            self.timer.stop()
        self.update(self.width() // 3, 0, self.width(), self.height())

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)

    def mouseMoveEvent(self, event):
        right = event.position().x() > self.width() * 0.53
        if right and not self.inside:
            self.pulse()
        self.inside = right
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        self.inside = False
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.position().x() > self.width() / 2:
            self.pulse()
        super().mousePressEvent(event)

    def compose(self, w, h):
        self.geometry_key = w, h
        self.dots.clear()
        self.digits.clear()
        for x in range(12, w-8, 9):
            level = int(20 + 39 * min(1, max(0, (x/w-.2)*2.5)))
            points = QPolygonF([QPointF(x,y) for y in range(11,h-7,9)])
            self.dots.append((points, self.shades[level]))
        # Fixed glyph coordinates are reused for every pulse and expose event.
        radius = min(189, w*.218)
        cx, cy = w-radius-42, h*.5
        for line in range(9):
            a = (line-4)/4
            for i in range(133):
                t = i*tau/133 + line*.003
                x = cx + (radius + a*14) * cos(t)
                y = cy + (h*.295 + 12*a)*sin(2*t) + a*6*cos(t)
                intensity = int(33 + 214*(.58+.42*cos(t*3-.8+a))*(1-.46*abs(a)))
                self.digits.append((QPointF(x-3, y-6), intensity, i, i*13 + line*9))

    def paintEvent(self, event):
        super().paintEvent(event)
        w,h = self.width(),self.height()
        if self.geometry_key != (w,h):
            self.compose(w,h)
        p = QPainter(self)
        for points, color in self.dots:
            p.setPen(color)
            p.drawPoints(points)
        p.setFont(self.font_digits)
        symbols = self.symbols
        active = self.timer.isActive()
        position = self.phase * 11
        for point, intensity, i, offset in self.digits:
            distance = (i - position) % 133
            if active and distance < 15:
                intensity = min(255, intensity + (15-distance)*9)
            p.setPen(self.shades[intensity])
            p.drawStaticText(point, symbols[(offset + self.phase) % len(symbols)])
        p.setPen(QColor("#8d8c86"))
        for x in (int(w-min(189,w*.218)*2-70),w-18):
            for y in (17,h-17):
                p.drawLine(x-3,y,x+3,y)
                p.drawLine(x,y-3,x,y+3)


class Segments(QProgressBar):
    def __init__(self, percent):
        super().__init__()
        self.setTextVisible(False)
        self.setFixedHeight(10)
        self.setRange(0, 1000)
        self.setValue(round((percent or 0) * 10))
        self.ink = QColor("#d8d6cb" if (percent or 0)>30 else
                          "#e3b783" if (percent or 0)>10 else "#f38f7c")
        if percent is not None:
            self.setToolTip(f"Осталось {percent:g}%  ·  Использовано {100-percent:g}%")

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#323231"))
        p.fillRect(QRectF(0,0,self.width()*self.value()/1000,self.height()),self.ink)
        p.setPen(QPen(QColor("#111111"),2))
        for x in range(6,self.width(),7):
            p.drawLine(x,0,x,self.height())


class Palette(QDialog):
    def __init__(self, parent, actions):
        super().__init__(parent)
        self.setWindowTitle("Команды")
        self.setFixedSize(490, 400)
        box = QVBoxLayout(self)
        box.setContentsMargins(15,15,15,15)
        self.query = QLineEdit()
        self.query.setPlaceholderText(">  Найти команду или профиль")
        self.query.setObjectName("command")
        box.addWidget(self.query)
        self.list = QListWidget()
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        box.addWidget(self.list)
        self.actions = actions
        self.selected = None
        for text, _ in actions:
            self.list.addItem(text)
        self.query.textChanged.connect(self.filter)
        self.query.returnPressed.connect(self.choose)
        self.list.itemClicked.connect(self.choose)
        self.list.itemActivated.connect(self.choose)
        self.filter("")
        self.query.installEventFilter(self)
        self.query.setFocus()

    def filter(self, text):
        first = -1
        for i, (name, _) in enumerate(self.actions):
            visible = text.strip().casefold() in name.casefold()
            self.list.item(i).setHidden(not visible)
            if visible and first < 0:
                first = i
        self.list.setCurrentRow(first)

    def choose(self):
        i = self.list.currentRow()
        if i >= 0 and not self.list.item(i).isHidden():
            self.selected = self.actions[i][1]
            self.accept()

    def eventFilter(self, obj, event):
        if event.type() == event.Type.KeyPress and event.key() in (Qt.Key_Down, Qt.Key_Up):
            step = 1 if event.key() == Qt.Key_Down else -1
            for i in range(self.list.currentRow()+step, self.list.count() if step>0 else -1, step):
                if not self.list.item(i).isHidden():
                    self.list.setCurrentRow(i)
                    break
            return True
        return super().eventFilter(obj, event)
