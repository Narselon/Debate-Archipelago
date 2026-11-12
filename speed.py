"""Emulator speed traps for BizHawk: speed_up and speed_down. They multiply, so both active = normal speed."""
from __future__ import annotations

import logging
import time

from manager import Effect
from viewmath import envelope

log = logging.getLogger("overlay.speed")


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


class _SpeedEffect(Effect):
    """params: factor (speed_up 1.1-4, default 2.0; speed_down 0.25-0.9, default 0.5), ease (seconds, 0-5, default 1.5:
    speed ramps toward the target and back instead of jumping)."""
    default_factor = 1.0
    limits = (0.25, 4.0)

    def start(self, params):
        self._abort = True
        speed = getattr(self.ctx, "speed", None)
        if speed is None:
            log.warning("%s needs BizHawk (window_match.process: EmuHawk.exe in the profile)", self.name)
            return
        self.target = _clamp(float(params.get("factor", self.default_factor)), *self.limits)
        self.ease = _clamp(float(params.get("ease", 1.5)), 0.0, 5.0)
        self.t0 = time.monotonic()
        speed.check_bridge()               # warns once if the Lua script isn't running in BizHawk
        self._abort = False
        self._apply(self.t0)

    def tick(self, now):
        if not self._abort:
            self._apply(now)

    def done(self):
        return self._abort

    def stop(self):
        if not self._abort:
            self.ctx.speed.release(self.name)

    def _apply(self, now):
        remaining = (self.ends_at - now) if self.ends_at else 1e9
        amount = envelope(now - self.t0, remaining, self.ease)
        self.ctx.speed.set_factor(self.name, 1.0 + (self.target - 1.0) * amount)


class SpeedUpEffect(_SpeedEffect):
    name = "speed_up"
    default_factor = 2.0
    limits = (1.1, 4.0)


class SpeedDownEffect(_SpeedEffect):
    name = "speed_down"
    default_factor = 0.5
    limits = (0.25, 0.9)
