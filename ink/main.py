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

from PySide6.QtGui import QKeySequence, QShortcut
from qtstrap import BaseApplication, BaseAppInfo, BaseMainWindow

from canvas import Canvas
from session import Owner, Peer


class Info(BaseAppInfo):
    NAME = 'Ansiboard Ink'
    PUBLISHER = 'Daelon'
    VERSION = '0.1'
    ICON_PATH = ''


class Window(BaseMainWindow):
    def __init__(self, board):
        super().__init__()
        self.board = board
        self.setCentralWidget(Canvas(board))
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
