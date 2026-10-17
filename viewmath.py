"""Pure geometry/timing helpers for zoom and rotate (no Qt, no Windows) so they can be unit-tested."""
from __future__ import annotations

import math


def smoothstep(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def envelope(elapsed: float, remaining: float, ease: float) -> float:
    """0 -> 1 over `ease` seconds after the start, and 1 -> 0 over the last `ease` seconds."""
    if ease <= 0:
        return 1.0
    return smoothstep(min(elapsed, remaining) / ease)


def zoom_view(screen_w: int, screen_h: int, factor: float, focus_x: float, focus_y: float) -> tuple:
    """Top-left corner of the visible area when magnifying by `factor` around a focus point,
    clamped so the view never leaves the screen."""
    vw, vh = screen_w / factor, screen_h / factor
    x = min(max(focus_x - vw / 2, 0), screen_w - vw)
    y = min(max(focus_y - vh / 2, 0), screen_h - vh)
    return int(round(x)), int(round(y))


def rotated_fit_scale(w: float, h: float, angle_deg: float, W: float, H: float) -> float:
    """Scale at which a w x h picture rotated by angle fits entirely inside a W x H window."""
    t = math.radians(angle_deg)
    c, s = abs(math.cos(t)), abs(math.sin(t))
    return min(W / (w * c + h * s), H / (w * s + h * c))


def parse_axis(name) -> tuple:
    """(scrolls_x, scrolls_y) from a profile value like horizontal | vertical | both."""
    n = str(name).strip().lower()
    if n in ("x", "h", "horizontal"):
        return True, False
    if n in ("y", "v", "vertical"):
        return False, True
    if n in ("both", "xy", "diagonal"):
        return True, True
    raise ValueError(f"unknown scroll axis {name!r} (use horizontal, vertical or both)")


def tile_origins(frac: float, size: float) -> list:
    """Where copies of a picture must be drawn so that a picture shifted by frac*size wraps around."""
    off = (frac % 1.0) * size
    return [off - size, off] if off > 1e-6 else [0.0]


class ScrollPath:
    """Position of a wrapping scroll, in window widths. Eases in, scrolls at `speed` (widths/second),
    and in the last `ease` seconds stops and glides to the nearest whole width, so the picture lines up
    again exactly when the effect ends (no snap)."""

    def __init__(self, speed: float, offset: float, ease: float):
        self.speed, self.offset, self.ease = speed, offset, ease
        self.travel = 0.0
        self.value = 0.0
        self._out_from = None

    def step(self, elapsed: float, remaining: float, dt: float) -> float:
        if self.ease > 0 and remaining <= self.ease:
            if self._out_from is None:
                self._out_from = self.value
            k = smoothstep(1 - remaining / self.ease)
            self.value = self._out_from + (round(self._out_from) - self._out_from) * k
        else:
            a = smoothstep(elapsed / self.ease) if self.ease > 0 else 1.0
            self.travel += self.speed * a * dt
            self.value = self.offset * a + self.travel
        return self.value