"""Wrapping scroll: the game picture slides sideways and/or vertically and wraps around to the other side.
Same technique as rotate (a capture redrawn over the game; inputs are unchanged)."""
from __future__ import annotations

import logging
import time

from PySide6.QtCore import QRectF, QTimer
from PySide6.QtGui import QColor, QPainter

from capture_overlay import CaptureOverlayEffect, _clamp
from overlay import OverlayWidget
from viewmath import ScrollPath, parse_axis, tile_origins

log = logging.getLogger("overlay.scroll")


class _ScrollWidget(OverlayWidget):
    def __init__(self):
        super().__init__(translucent=False, click_through=False, layer=0)
        self.frame = None
        self.fx = 0.0     # shift as a fraction of the window width / height (wraps at 1)
        self.fy = 0.0

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(0, 0, 0))
        if self.frame is None:
            return
        w, h = self.width(), self.height()
        for y in tile_origins(self.fy, h):
            for x in tile_origins(self.fx, w):
                p.drawImage(QRectF(x, y, w, h), self.frame)


class ScrollEffect(CaptureOverlayEffect):
    """params: axis (horizontal | vertical | both, default horizontal), speed (window widths per second,
    -0.5..0.5, default 0.15; negative reverses direction), offset (static shift in widths, default 0; with
    speed 0 and offset 0.5 the picture is cut in half and swapped), ease (seconds, 0-5, default 1.5),
    plus the capture options fps / quality / mirror. It glides back to its normal position before ending."""
    name = "scroll"
    widget_class = _ScrollWidget

    def configure(self, params):
        try:
            self.axis_x, self.axis_y = parse_axis(params.get("axis", "horizontal"))
        except ValueError as e:
            log.warning("%s; using horizontal", e)
            self.axis_x, self.axis_y = True, False
        self.speed = _clamp(float(params.get("speed", 0.15)), -0.5, 0.5)   # slow on purpose (photosensitivity)
        self.offset = _clamp(float(params.get("offset", 0.0)), -1.0, 1.0)
        self.ease = _clamp(float(params.get("ease", 1.5)), 0.0, 5.0)
        self._timer = None

    def on_ready(self):
        # the manager ticks at 20 Hz; scrolling needs a smoother clock of its own
        self.path = ScrollPath(self.speed, self.offset, self.ease)
        self._last = time.monotonic()
        self._timer = QTimer()
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._frame)
        self._timer.start()

    def _frame(self):
        now = time.monotonic()
        dt, self._last = min(now - self._last, 0.1), now
        remaining = (self.ends_at - now) if self.ends_at else 1e9
        v = self.path.step(now - self.t0, remaining, dt)
        self.w.fx = v if self.axis_x else 0.0
        self.w.fy = v if self.axis_y else 0.0
        self.w.frame = self.buf.get(now, 0)
        self.w.update()

    def update_view(self, now):
        pass   # driven by the 16 ms timer above

    def stop(self):
        if self._timer is not None:
            self._timer.stop()
        super().stop()