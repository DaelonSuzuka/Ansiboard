# /// script
# requires-python = ">=3.10,<3.15"
# dependencies = [
#   "qtstrap @ git+https://github.com/qtstrap/qtstrap.git@6ca076aab8dfb46b385c949189db837f9060417b",
#   "PySide6==6.12.1",
# ]
# ///
"""Run `uv run ink/main.py` then `uv run ink/main.py --join 127.0.0.1`.

For a trusted LAN, pass --listen <desktop LAN IP> on the owner and --join
<desktop LAN IP> on the other machine. No authentication or persistence.
Left drag to draw. Ctrl+Z undoes the last completed stroke on both screens.
"""
import argparse

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QActionGroup, QIcon, QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtWidgets import QToolBar
from qtstrap import BaseApplication, BaseAppInfo, BaseMainWindow

from canvas import Canvas, PENS, draw
from session import Owner, Peer


class Info(BaseAppInfo):
    NAME = 'Ansiboard Ink'
    PUBLISHER = 'Daelon'
    VERSION = '0.1'
    ICON_PATH = ''


def swatch(color, size):
    image = QPixmap(96, 56)
    image.setDevicePixelRatio(2)
    image.fill(Qt.white)
    stroke = [dict(x=x, y=y, pressure=.55) for x, y in
              [(6, 19), (17, 6), (27, 21), (42, 9)]]
    stroke[0]['pen'] = (color, size)
    with QPainter(image) as p:
        p.setRenderHint(QPainter.Antialiasing)
        for n in range(1, len(stroke) + 1):
            draw(p, stroke, n)
        draw(p, stroke, len(stroke), tail=True)
    return QIcon(image)


class Window(BaseMainWindow):
    def __init__(self, board):
        super().__init__()
        self.board = board
        canvas = Canvas(board)
        self.setCentralWidget(canvas)
        self.pens = QToolBar('Pens', self)
        self.pens.setObjectName('Pens')
        self.pens.setIconSize(QSize(48, 28))
        self.pens.setStyleSheet('QToolButton { padding: 4px; border: 2px solid transparent; }'
                                'QToolButton:hover { background: palette(midlight); }'
                                'QToolButton:checked { border-color: palette(highlight); }')
        self.addToolBar(Qt.BottomToolBarArea, self.pens)
        group = QActionGroup(self.pens)
        for name, color, size in PENS:
            action = self.pens.addAction(swatch(color, size), name)
            group.addAction(action)
            action.setData((color, size))
            action.setCheckable(True)
            action.setChecked(canvas.pen == (color, size))
        group.triggered.connect(lambda action: setattr(canvas, 'pen', action.data()))
        toggle = self.pens.toggleViewAction()
        toggle.setShortcut('Tab')
        self.addAction(toggle)
        self.undo = QShortcut(QKeySequence.Undo, self)
        self.undo.activated.connect(board.undo)
        board.status.connect(self.show_status)
        self.resize(960, 540)
        if isinstance(board, Owner):
            board.describe()
        else:
            board.connect_to_owner()

    def closeEvent(self, event):
        self.board.close()
        super().closeEvent(event)

    def show_status(self, status):
        self.setWindowTitle(f'Ansiboard  ·  {status}  ·  Unsaved')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    role = parser.add_mutually_exclusive_group()
    role.add_argument('--listen', default='127.0.0.1', help='Bind to this IP (default: local only)')
    role.add_argument('--join', metavar='HOST', help='Connect to an owner instead of hosting')
    parser.add_argument('--port', type=int, default=43000)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error('Choose a port between 1 and 65535')
    app = BaseApplication(Info)
    try:
        board = Peer(args.join, args.port) if args.join else Owner(args.listen, args.port)
    except RuntimeError as e:
        parser.error(str(e))
    window = Window(board)
    window.show()
    return app.exec()


if __name__ == '__main__':
    raise SystemExit(main())
