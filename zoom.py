"""Zoomed-in screen via the Magnification API: eases in, holds, eases back out.
Magnifies the whole PRIMARY monitor; if the emulator is on another monitor, move it or use rotate instead."""
from __future__ import annotations

import logging
import time

from PySide6.QtCore import QTimer

import magnifier
from manager import Effect
from viewmath import bounce_position, envelope, zoom_view

log = logging.getLogger("overlay.zoom")


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


class ZoomEffect(Effect):
    """params: factor (1.2-6, default 2), ease (seconds, 0-5, default 1.5),
    focus_x / focus_y (0-1 within the game window, default 0.5 = centre),
    bounce (true/false: the zoomed view drifts around and bounces off the game window's edges),
    bounce_speed (window widths per second, 0.02-0.4, default 0.1)"""
    name = "zoom"

    def start(self, params):
        self._abort, self._timer = True, None
        if not magnifier.available():
            log.warning("zoom needs Windows")
            return
        self.factor = _clamp(float(params.get("factor", 2.0)), 1.2, 6.0)
        self.ease = _clamp(float(params.get("ease", 1.5)), 0.0, 5.0)
        self.fx = _clamp(float(params.get("focus_x", 0.5)), 0.0, 1.0)
        self.fy = _clamp(float(params.get("focus_y", 0.5)), 0.0, 1.0)
        self.bounce = bool(params.get("bounce", False))
        self.bounce_speed = _clamp(float(params.get("bounce_speed", 0.1)), 0.02, 0.4)
        if not magnifier.begin("zoom"):
            return
        self._abort = False
        self.t0 = time.monotonic()
        self._rect, self._rect_at = None, 0.0
        self._apply(self.t0)
        if self.bounce:                         # the manager ticks at 20 Hz; panning needs a smoother clock
            self._timer = QTimer()
            self._timer.setInterval(16)
            self._timer.timeout.connect(lambda: self._apply(time.monotonic()))
            self._timer.start()

    def tick(self, now):
        if not self._abort and self._timer is None:
            self._apply(now)

    def done(self):
        return self._abort

    def stop(self):
        if self._abort:
            return
        if self._timer is not None:
            self._timer.stop()
        magnifier.set_transform(1.0, 0, 0)
        magnifier.end("zoom")

    def _game_rect(self, now):
        if self._rect is None or now - self._rect_at > 0.5:      # window lookup is slow; refresh twice a second
            self._rect, self._rect_at = self.ctx.target.physical(), now
        return self._rect

    def _apply(self, now):
        remaining = (self.ends_at - now) if self.ends_at else 1e9
        amount = envelope(now - self.t0, remaining, self.ease)
        factor = 1.0 + (self.factor - 1.0) * amount
        sw, sh = magnifier.screen_size()
        l, t, r, b = self._game_rect(now)
        fx, fy = l + self.fx * (r - l), t + self.fy * (b - t)
        if self.bounce:
            tt = now - self.t0
            fx = bounce_position(fx, self.bounce_speed * (r - l), tt, l, r)
            fy = bounce_position(fy, self.bounce_speed * (b - t) * 0.8, tt, t, b)
        x, y = zoom_view(sw, sh, factor, fx, fy)
        magnifier.set_transform(factor, x, y)