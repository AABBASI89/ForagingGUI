# ir_test_dialog.py
#
# "Test IR Sensors": live strip chart of the IR beam on the Bpod
# behavior port. The Bpod reports the port photogate as a digital level
# (Port In = beam broken), so the trace has two levels, not a continuous
# voltage.

import time

from PyQt5.QtWidgets import QDialog, QVBoxLayout, QLabel, QWidget
from PyQt5.QtGui import QPainter, QPen, QColor
from PyQt5.QtCore import Qt, QTimer

import config


class TracePlot(QWidget):

    def __init__(self, window_s):

        super().__init__()

        self.window_s = window_s

        # (time, level) transitions; level 1 = beam broken
        self.edges = [(time.time(), 0)]

        self.setMinimumSize(480, 220)

    def add_edge(self, level):

        self.edges.append((time.time(), level))

        cutoff = time.time() - self.window_s - 5

        while len(self.edges) > 2 and self.edges[1][0] < cutoff:

            self.edges.pop(0)

        self.update()

    def paintEvent(self, event):

        p = QPainter(self)

        p.fillRect(self.rect(), QColor(20, 20, 20))

        left, right, top, bottom = 60, 10, 15, 25

        w = self.width() - left - right

        h = self.height() - top - bottom

        now = time.time()

        def xpos(t):

            return left + w * (1 - (now - t) / self.window_s)

        def ypos(level):

            return top + h * (1 - level)

        p.setPen(QPen(QColor(90, 90, 90), 1))

        p.drawLine(left, top, left, top + h)

        p.drawLine(left, top + h, left + w, top + h)

        p.setPen(QColor(200, 200, 200))

        p.drawText(5, int(ypos(1)) + 5, "Broken")

        p.drawText(5, int(ypos(0)) + 5, "Clear")

        p.drawText(left, self.height() - 5, f"-{self.window_s:.0f} s")

        p.drawText(left + w - 15, self.height() - 5, "now")

        p.setPen(QPen(QColor(80, 220, 120), 2))

        prev_x, prev_y = None, None

        for i, (t, level) in enumerate(self.edges):

            x = max(left, xpos(t))

            y = ypos(level)

            if prev_x is not None:

                p.drawLine(int(prev_x), int(prev_y), int(x), int(prev_y))

                p.drawLine(int(x), int(prev_y), int(x), int(y))

            prev_x, prev_y = x, y

        p.drawLine(int(prev_x), int(prev_y), left + w, int(prev_y))


class IRTestDialog(QDialog):

    def __init__(self, valve, parent=None):

        super().__init__(parent)

        self.setWindowTitle(
            f"Test IR Sensors - Bpod behavior port {valve.ir_port}"
        )

        self.plot = TracePlot(config.IR_PLOT_WINDOW_S)

        self.stateLabel = QLabel()

        self.countLabel = QLabel()

        self.breaks = 0

        layout = QVBoxLayout(self)

        layout.addWidget(self.stateLabel)

        layout.addWidget(self.plot, 1)

        layout.addWidget(self.countLabel)

        self.set_level(1 if valve.ir_broken else 0, record=False)

        # Scroll the time axis
        self.timer = QTimer(self)

        self.timer.timeout.connect(self.plot.update)

        self.timer.start(33)

    def set_level(self, level, record=True):

        if record:

            self.plot.add_edge(level)

        else:

            self.plot.edges = [(time.time(), level)]

        if level:

            self.stateLabel.setText("Beam BROKEN")

            if record:

                self.breaks += 1

        else:

            self.stateLabel.setText("Beam clear")

        self.countLabel.setText(f"Beam breaks: {self.breaks}")

    def on_valve_event(self, event, details):

        if event == "IRBroken":

            self.set_level(1)

        elif event == "IRCleared":

            self.set_level(0)
