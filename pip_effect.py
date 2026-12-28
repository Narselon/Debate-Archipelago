"""Picture-in-picture: captures the game window and shows a small (optionally mirrored/flipped/delayed) copy."""
from __future__ import annotations

import logging
import time

from PySide6.QtCore import QTimer
from PySide6.QtGui import QColor, QPainter, QPen

from capture import CaptureLoop
from delaybuf import DelayBuffer
from manager import Effect
from overlay import OverlayWidget, exclude_when_ready, stream_visible
from viewmath import pip_position

log = logging.getLogger("overlay.pip")


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


class _PipWidget(OverlayWidget):
    def __init__(self):
        super().__init__(translucent=False, click_through=False, layer=2)   # non-layered, so it can be capture-excluded
        self.frame = None

    def paintEvent(self, _):
        p = QPainter(self)
        if self.frame is not None:
            p.drawImage(self.rect(), self.frame)
        else:
            p.fillRect(self.rect(), QColor(0, 0, 0))
        p.setPen(QPen(QColor(255, 255, 255), 3))
        p.drawRect(self.rect().adjusted(1, 1, -2, -2))


class PipEffect(Effect):
    """params: scale (0.1-0.6, default 0.3), corner (tl|tr|bl|br), mode (normal|mirror|flip),
    delay (seconds, 0-5), fps (5-30),
    bounce (true/false: drift away from the corner and bounce off the game window's edges),
    bounce_speed (window widths per second, 0.02-0.4, default 0.12)"""
    name = "pip"

    def start(self, params):
        self._loop, self.w, self._stopped, self._timer = None, None, False, None
        self._t_bounce = None
        try:
            import mss  # noqa: F401
        except ImportError:
            log.warning("pip needs `pip install mss`")
            return
        self.scale = _clamp(float(params.get("scale", 0.3)), 0.1, 0.6)
        self.corner = params.get("corner", "br")
        self.mode = params.get("mode", "mirror")
        self.delay = _clamp(float(params.get("delay", 0)), 0, 5)
        self.fps = _clamp(int(params.get("fps", 20)), 5, 30)
        self.bounce = bool(params.get("bounce", False))
        self.bounce_speed = _clamp(float(params.get("bounce_speed", 0.12)), 0.02, 0.4)
        self.buf = DelayBuffer()
        self.w = _PipWidget()
        self._sync()
        self.w.show()
        exclude_when_ready(self.w, self._begin_capture)   # capture only starts once we're hidden from it

    def _begin_capture(self, ok):
        if self._stopped:
            return
        if not ok:
            log.warning("PiP could not be hidden from screen capture; it may show itself where it overlaps the game")
        self._last_sync = time.monotonic()
        self._loop = CaptureLoop(lambda: self._shared["region"], lambda: self._shared["size"],
                                 self.buf, self.fps, self.mode,
                                 hwnd_fn=(lambda: self._shared["hwnd"]) if stream_visible() else None)
        self._loop.start()
        if self.bounce:                         # the manager ticks at 20 Hz; bouncing needs a smoother clock
            self._t_bounce = time.monotonic()
            self._timer = QTimer()
            self._timer.setInterval(16)
            self._timer.timeout.connect(lambda: self._place(time.monotonic()))
            self._timer.start()

    def tick(self, now):
        if self._loop is None:
            return
        if now - self._last_sync > 1.0:       # follow the emulator window
            self._sync()
            self._last_sync = now
        self.w.frame = self.buf.get(now, self.delay)
        self.w.update()

    def stop(self):
        self._stopped = True
        if self._timer is not None:
            self._timer.stop()
        if self._loop is not None:
            self._loop.stop()
        if self.w is not None:
            self.w.close()

    def _place(self, now):
        r, (pw, ph) = self._rect, self._size_dip
        elapsed = None if self._t_bounce is None else now - self._t_bounce
        x, y = pip_position(r.left(), r.top(), r.width(), r.height(), pw, ph, self.corner, 16,
                            elapsed, self.bounce_speed if self.bounce else 0.0)
        self.w.setGeometry(int(x), int(y), pw, ph)

    def _sync(self):
        r = self.ctx.target.rect()                       # DIPs, for placing the widget
        self._rect = r                                   # cached: the bounce timer must not search for windows
        self._size_dip = (max(1, int(r.width() * self.scale)), max(1, int(r.height() * self.scale)))
        self._place(time.monotonic())
        l, t, rr, b = self.ctx.target.physical()         # physical pixels, for capturing
        self._shared = {"region": (l, t, rr - l, b - t),
                        "size": (max(1, int((rr - l) * self.scale)), max(1, int((b - t) * self.scale))),
                        "hwnd": self.ctx.target.hwnd() if stream_visible() else None}