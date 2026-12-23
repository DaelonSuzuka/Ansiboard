"""Run with Qtstrap and PySide6: python ink/test_ink.py"""
import os
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QInputDevice, QPointingDevice, QTabletEvent
from PySide6.QtTest import QTest
from main import BaseApplication, Info, Owner, Peer, Window


def wait_for(predicate):
    for _ in range(300):
        if predicate():
            return
        QTest.qWait(10)
    raise AssertionError('Timed out waiting for board state')


class Ink(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = BaseApplication(Info)

    def setUp(self):
        self.owner = Owner('127.0.0.1', 0)
        self.addCleanup(self.owner.server.close)
        self.host = self.show(self.owner)
        self.other = self.join()

    def show(self, board):
        window = Window(board)
        window.show()
        self.addCleanup(window.close)
        return window.centralWidget()

    def join(self):
        peer = Peer('127.0.0.1', self.owner.server.serverPort())
        canvas = self.show(peer)
        wait_for(lambda: peer.ready)
        return canvas

    def test_live_late_join_and_global_undo(self):
        a, b = self.host, self.other
        blank = a.paper.copy()
        QTest.mousePress(b, Qt.LeftButton, pos=QPoint(80, 80))
        QTest.mouseMove(b, QPoint(220, 140))
        self.assertNotEqual(b.paper, blank)
        wait_for(lambda: a.paper == b.paper)
        self.assertTrue(self.owner.wet)
        self.assertFalse(self.owner.history)
        c = self.join()
        self.assertEqual(c.paper, a.paper)
        QTest.mouseRelease(b, Qt.LeftButton, pos=QPoint(280, 180))
        wait_for(lambda: all(len(w.board.history) == 1 for w in (a,b,c)))
        drawing = a.paper.copy()
        self.assertEqual(drawing, c.paper)
        QTest.mouseClick(a, Qt.LeftButton, pos=QPoint(440, 250))
        wait_for(lambda: len(c.board.history) == 2)
        self.assertNotEqual(c.paper, drawing)
        QTest.keyClick(c, Qt.Key_Z, Qt.ControlModifier)
        wait_for(lambda: all(w.paper == drawing for w in (a,b,c)))
        self.owner.undo()
        wait_for(lambda: all(w.paper == blank for w in (a,b,c)))

    def test_disconnect_mid_stroke_and_resume(self):
        a, b = self.host, self.other
        QTest.mousePress(b, Qt.LeftButton, pos=QPoint(100, 50))
        wait_for(lambda: self.owner.wet)
        b.board.ws.abort()
        wait_for(lambda: not self.owner.wet and not b.board.ready)
        QTest.mouseRelease(b, Qt.LeftButton, pos=QPoint(200, 50))
        self.assertEqual(a.paper, b.paper)
        QTest.mouseClick(a, Qt.LeftButton, pos=QPoint(200, 100))
        wait_for(lambda: b.board.ready)
        self.assertEqual(a.paper, b.paper)
        self.assertEqual(len(b.board.history), 1)

    def test_local_pens_shared_ink(self):
        a, b = self.host, self.other
        dock = b.window().pens
        red = next(action for action in dock.actions() if action.text() == 'Red')
        QTest.mouseClick(dock.widgetForAction(red), Qt.LeftButton)
        self.assertTrue(red.isChecked())
        self.assertNotEqual(a.pen, b.pen)
        pos = b.rect().center()
        reference = self.show(Owner('127.0.0.1', 0))
        QTest.mouseClick(reference, Qt.LeftButton, pos=pos)
        offset = (pos.toPointF() - b.origin) * b.devicePixelRatioF()
        pixel = QPoint(int(offset.x()), int(offset.y()))
        QTest.mousePress(b, Qt.LeftButton, pos=pos)
        wait_for(lambda: a.paper.pixelColor(pixel).name() == b.pen[0])
        QTest.mouseClick(a, Qt.LeftButton, pos=pos)
        wait_for(lambda: len(b.board.history) == 1)
        QTest.mouseRelease(b, Qt.LeftButton, pos=pos + QPoint(50, 0))
        wait_for(lambda: len(b.board.history) == 2)
        late = self.join()
        self.assertEqual(a.paper, late.paper)
        self.assertEqual(b.paper, late.paper)
        self.assertEqual(late.paper.pixelColor(pixel).name(), b.pen[0])
        self.owner.undo()
        wait_for(lambda: late.paper == reference.paper)
        QTest.keyClick(late, Qt.Key_Tab)
        self.assertFalse(late.window().pens.isVisible())
        self.assertTrue(dock.isVisible())

    def test_pen_samples(self):
        pen = QPointingDevice('test', 47, QInputDevice.DeviceType.Stylus,
                              QPointingDevice.PointerType.Pen, QInputDevice.Capability.Pressure, 1, 3)
        for phase, pressure, button, buttons in [
            (QEvent.TabletPress, .25, Qt.LeftButton, Qt.LeftButton),
            (QEvent.TabletMove, .75, Qt.NoButton, Qt.LeftButton | Qt.RightButton),
            (QEvent.TabletRelease, 0., Qt.LeftButton, Qt.NoButton),
        ]:
            p = QPoint(80 + int(100 * pressure), 90)
            event = QTabletEvent(phase, pen, p, p, pressure, 15., -12., 0., 10., 0.,
                                 Qt.NoModifier, button, buttons)
            self.other.tabletEvent(event)
        wait_for(lambda: self.owner.history)
        point = self.owner.history[0][1]
        self.assertEqual(point['tool'], 'Pen')
        self.assertEqual(point['tilt'], [15, -12])
        self.assertEqual(point['buttons'], (Qt.LeftButton | Qt.RightButton).value)
        self.assertAlmostEqual(point['pressure'], .75)


if __name__ == '__main__':
    unittest.main()
