"""Rotated screen: a capture of the game window, redrawn rotated on top of it (the real window stays upright
underneath, so inputs are unchanged). Needs capture-exclusion to work, otherwise it would capture itself."""
from __future__ import annotations

from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QPainter

from capture_overlay import CaptureOverlayEffect, _clamp
from overlay import OverlayWidget
from viewmath import envelope, rotated_fit_scale


class _RotateWidget(OverlayWidget):
    def __init__(self):
        super().__init__(translucent=False, click_through=False, layer=0)
        self.frame = None
        self.theta = 0.0

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(0, 0, 0))     # hides the real window underneath
        if self.frame is None:
            return
        w, h = self.width(), self.height()
        s = rotated_fit_scale(w, h, self.theta, w, h)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        p.translate(w / 2, h / 2)
        p.rotate(self.theta)
        p.scale(s, s)
        p.drawImage(QRectF(-w / 2, -h / 2, w, h), self.frame)


class RotateEffect(CaptureOverlayEffect):
    """params: angle (degrees, default 180), spin (degrees/second added over time, +-45 max, default 0),
    ease (seconds, 0-5, default 1.5), mirror (true/false), fps (10-60, default 30), quality (0.4-1.0, default 1.0).
    Shows a copy of the game that lags a frame or two behind; lower fps/quality if your PC struggles."""
    name = "rotate"
    widget_class = _RotateWidget

    def configure(self, params):
        self.angle = float(params.get("angle", 180))
        self.spin = _clamp(float(params.get("spin", 0)), -45.0, 45.0)    # slow on purpose (photosensitivity)
        self.ease = _clamp(float(params.get("ease", 1.5)), 0.0, 5.0)

    def update_view(self, now):
        elapsed = now - self.t0
        remaining = (self.ends_at - now) if self.ends_at else 1e9
        amount = envelope(elapsed, remaining, self.ease)
        self.w.theta = amount * (self.angle + self.spin * elapsed)