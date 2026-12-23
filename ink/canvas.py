from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QPointingDevice
from PySide6.QtWidgets import QWidget


PAPER = QRectF(0, 0, 1600, 900)
PENS = [
    ('Black', '#17191d', 1.0),
    ('Fine black', '#17191d', 0.5),
    ('Bold black', '#17191d', 2.2),
    ('Blue', '#225bda', 1.2),
    ('Red', '#d32941', 1.2),
    ('Green', '#008560', 1.2),
    ('Violet', '#8538ca', 1.2),
]
DEFAULT_PEN = PENS[0][1:]


def xy(point):
    return QPointF(point['x'], point['y'])


def draw(painter, stroke, n, tail=False):
    """Ink through the last midpoint; the tip beyond it is still provisional."""
    last = xy(stroke[n - 1])
    previous = xy(stroke[n - 2]) if n > 1 else last
    middle = (previous + last) / 2
    color, size = stroke[0].get('pen', DEFAULT_PEN)
    width = size * (1.4 + 5 * stroke[n - 1]['pressure'])
    painter.setPen(QPen(QColor(color), width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    if tail:
        if n > 1:
            painter.drawLine(middle, last)
    elif n == 1:
        painter.drawPoint(last)
    else:
        start = (xy(stroke[n - 3]) + previous) / 2 if n > 2 else previous
        curve = QPainterPath(start)
        curve.quadTo(previous, middle)
        painter.drawPath(curve)


class Canvas(QWidget):
    tablet_sample = Signal(object)  # before tool mapping, including hover and eraser

    def __init__(self, board):
        super().__init__()
        self.board = board
        self.pen = DEFAULT_PEN
        self.pointer = None
        self.paper = QImage()
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self.setCursor(Qt.CrossCursor)
        board.changed.connect(self.rebuild)
        board.sample.connect(self.append)
        board.finished.connect(self.finish)

    def resizeEvent(self, event):
        self.rebuild()

    def rebuild(self):
        if not self.board.local:
            self.pointer = None
        # One shared coordinate space even when the screens differ in aspect and DPI.
        self.scale = min(self.width() / PAPER.width(), self.height() / PAPER.height())
        if not self.scale:
            self.paper = QImage()
            return
        self.origin = QPointF(self.width(), self.height()) / 2 - PAPER.center() * self.scale
        size = (PAPER.size() * (self.scale * self.devicePixelRatioF())).toSize()
        self.paper = QImage(size, QImage.Format_RGB32)
        self.paper.fill(Qt.white)
        with self.painter() as p:
            for stroke in self.board.history:
                for n in range(1, len(stroke) + 1):
                    draw(p, stroke, n)
                draw(p, stroke, len(stroke), tail=True)
            for stroke in self.board.wet.values():
                for n in range(1, len(stroke) + 1):
                    draw(p, stroke, n)
        self.update()

    def painter(self):
        p = QPainter(self.paper)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(self.paper.width() / PAPER.width(), self.paper.height() / PAPER.height())
        return p

    def append(self, stroke, tail=False):
        if self.paper.isNull():
            return
        with self.painter() as p:
            draw(p, stroke, len(stroke), tail)
        self.update()

    def finish(self, stroke):
        if self.board.wet:
            # Overlapping pens can interleave samples. Stack by release, as replay does.
            self.rebuild()
        else:
            self.append(stroke, tail=True)

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.fillRect(self.rect(), QColor('#25282d'))
            if not self.paper.isNull():
                p.translate(self.origin)
                p.scale(self.scale, self.scale)
                p.drawImage(PAPER, self.paper)
                p.setClipRect(PAPER)
                p.setRenderHint(QPainter.Antialiasing)
                for stroke in self.board.wet.values():
                    draw(p, stroke, len(stroke), tail=True)

    def input(self, event, phase, tool, pressure, **extra):
        event.accept()
        if not self.board.ready or self.paper.isNull():
            return
        pos = (event.position() - self.origin) / self.scale
        if phase == 'begin':
            if self.pointer or not PAPER.contains(pos):
                return
            self.pointer = tool
        elif self.pointer != tool:
            return
        point = dict(x=max(0., min(PAPER.width(), pos.x())),
                     y=max(0., min(PAPER.height(), pos.y())),
                     t=event.timestamp(), pressure=pressure, tool=tool,
                     buttons=event.buttons().value, button=event.button().value, **extra)
        if phase == 'begin':
            point['pen'] = list(self.pen)
            self.board.begin(point)
        elif phase == 'move':
            self.board.move(point)
        else:
            self.board.end(point)
            self.pointer = None

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.input(event, 'begin', 'mouse', 0.55)

    def mouseDoubleClickEvent(self, event):
        self.mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.LeftButton:
            self.input(event, 'move', 'mouse', 0.55)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.input(event, 'end', 'mouse', 0.55)

    def tabletEvent(self, event):
        event.accept()  # don't also synthesize a mouse stroke
        phase = {QEvent.TabletPress: 'begin', QEvent.TabletMove: 'move',
                 QEvent.TabletRelease: 'end'}[event.type()]
        tool = event.pointerType()
        axes = dict(tilt=[event.xTilt(), event.yTilt()], rotation=event.rotation(),
                    tangential=event.tangentialPressure(), z=event.z())
        self.tablet_sample.emit(dict(phase=phase, tool=tool.name, t=event.timestamp(),
                                     x=event.position().x(), y=event.position().y(),
                                     pressure=event.pressure(), button=event.button().value,
                                     buttons=event.buttons().value, **axes))
        if tool != QPointingDevice.PointerType.Pen:
            return
        if phase != 'move' and event.button() != Qt.LeftButton:
            return
        self.input(event, phase, tool.name, event.pressure(), **axes)
