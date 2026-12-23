"""One in-memory board. The owner orders releases and undo, never pen motion."""
import json
import re
from uuid import uuid4

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtNetwork import QHostAddress
from PySide6.QtWebSockets import QWebSocket, QWebSocketServer


class Board(QObject):
    changed = Signal()           # replay the board
    sample = Signal(object)     # append one segment from a growing stroke
    finished = Signal(object)   # draw its last half-segment
    status = Signal(str)

    def __init__(self):
        super().__init__()
        self.history = []
        self.wet = {}
        self.ready = False
        self.local = None

    def begin(self, point):
        if self.ready and self.local is None:
            self.local = uuid4().hex
            self.submit('begin', self.local, point)

    def move(self, point):
        if self.local:
            self.submit('move', self.local, point)

    def end(self, point):
        if self.local:
            self.move(point)
            self.submit('end', self.local, None)
            self.local = None

    def undo(self):
        if self.ready:
            self.submit('undo', None, None)

    def apply(self, op, key, point):
        if op == 'undo':
            if self.history:
                self.history.pop()
                self.changed.emit()
        elif op == 'cancel':
            self.wet.pop(key)
            self.changed.emit()
        elif op == 'end':
            stroke = self.wet.pop(key)
            self.history.append(stroke)
            self.finished.emit(stroke)
        else:
            if op == 'begin':
                self.wet[key] = []
            self.wet[key].append(point)
            self.sample.emit(self.wet[key])


def valid_point(point):
    if not isinstance(point, dict):
        return False
    if 'pen' in point:
        pen = point['pen']
        if not (isinstance(pen, list) and len(pen) == 2
                and isinstance(pen[0], str) and re.fullmatch(r'#[0-9a-fA-F]{6}', pen[0])
                and type(pen[1]) in (int, float) and 0 < pen[1] <= 16):
            return False
    return all(type(point.get(k)) in (int, float) and lo <= point[k] <= hi
               for k, lo, hi in [('x', 0, 1600), ('y', 0, 900), ('pressure', 0, 1)])


class Owner(Board):
    def __init__(self, address, port):
        super().__init__()
        self.peers = {}  # socket -> its one active stroke, if any
        self.server = QWebSocketServer('Ansiboard', QWebSocketServer.NonSecureMode, self)
        self.server.newConnection.connect(self.accept)
        host = QHostAddress(address)
        if host.isNull() or not self.server.listen(host, port):
            raise RuntimeError(f'Cannot listen on {address}:{port}: {self.server.errorString()}')
        self.ready = True

    def close(self):
        self.server.close()
        for ws in tuple(self.peers):
            ws.abort()

    def describe(self):
        self.status.emit(f'Owner · {self.server.serverAddress().toString()}:{self.server.serverPort()} · {len(self.peers)} connected')

    def accept(self):
        ws = self.server.nextPendingConnection()
        if ws.origin() or ws.requestUrl().path() != '/ink':
            ws.close()
            ws.deleteLater()
            return
        ws.setMaxAllowedIncomingMessageSize(4096)
        self.peers[ws] = None
        ws.disconnected.connect(lambda: self.drop(ws))
        ws.textMessageReceived.connect(lambda text: self.receive(ws, text))
        ws.sendTextMessage(json.dumps(['board', self.history, self.wet]))
        self.describe()

    def drop(self, ws):
        key = self.peers.pop(ws)
        if key:
            self.submit('cancel', key, None)
        ws.deleteLater()
        self.describe()

    def receive(self, ws, text):
        try:
            op, key, point = json.loads(text)
            current = self.peers[ws]
            if op == 'undo':
                self.undo()
                return
            if op == 'begin':
                if current or not isinstance(key, str) or len(key) != 32 or key in self.wet:
                    raise ValueError
                if not valid_point(point):
                    raise ValueError
                self.peers[ws] = key
            elif not current or key != current:
                raise ValueError
            elif op == 'end':
                self.peers[ws] = None
                point = None
            elif op != 'move' or not valid_point(point):
                raise ValueError
            self.submit(op, key, point, ws)
        except (TypeError, ValueError, RecursionError):
            ws.close()

    def submit(self, op, key, point, sender=None):
        self.apply(op, key, point)
        message = json.dumps([op, key, point], separators=(',', ':'))
        for ws in tuple(self.peers):
            # The sender already painted its samples. Only the owner commits them.
            if ws is not sender or op == 'end':
                ws.sendTextMessage(message)


class Peer(Board):
    def __init__(self, host, port):
        super().__init__()
        self.url = QUrl(f'ws://{host}:{port}/ink')
        self.ws = QWebSocket(parent=self)
        self.retry = QTimer(self, singleShot=True, interval=1200)
        self.retry.timeout.connect(self.connect_to_owner)
        self.ws.disconnected.connect(self.offline)
        self.ws.errorOccurred.connect(self.offline)
        self.ws.textMessageReceived.connect(self.receive)

    def close(self):
        self.ws.abort()
        self.retry.stop()

    def connect_to_owner(self):
        self.status.emit(f'Connecting to {self.url.host()}…')
        self.ws.open(self.url)

    def offline(self):
        self.ready = False
        self.local = None
        self.wet.clear()
        self.changed.emit()
        self.status.emit('Offline · read only · retrying…')
        self.retry.start()

    def receive(self, text):
        op, key, data = json.loads(text)
        if op == 'board':
            self.retry.stop()
            self.history, self.wet = key, data
            self.ready = True
            self.changed.emit()
            self.status.emit(f'Connected to {self.url.host()}')
        elif self.ready:
            self.apply(op, key, data)

    def submit(self, op, key, point):
        if op in ('begin', 'move'):
            self.apply(op, key, point)
        self.ws.sendTextMessage(json.dumps([op, key, point], separators=(',', ':')))
