"""Base for effects that cover the game with a redrawn copy of it (rotate, scroll).
The real window keeps running unchanged underneath, so inputs are unaffected. The overlay must be hidden
from screen capture, otherwise it would capture itself; if Windows refuses, the effect cancels itself."""
from __future__ import annotations

import logging
import time

from capture import CaptureLoop
from delaybuf import DelayBuffer
from manager import Effect
from overlay import exclude_when_ready

log = logging.getLogger("overlay.capture_overlay")


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def _have_mss() -> bool:
    try:
        import mss  # noqa: F401
        return True
    except ImportError:
        return False


class CaptureOverlayEffect(Effect):
    """Subclasses set `widget_class` (an OverlayWidget with a `.frame` attribute) and implement
    configure(params), update_view(now) and optionally on_ready().
    Common params: fps (10-60, default 30), quality (0.4-1.0, default 1.0), mirror (true/false)."""
    widget_class = None

    def start(self, params):
        self._abort, self._ready, self._stopped = False, False, False
        self._loop, self.w = None, None
        if not _have_mss():
            log.warning("%s needs `pip install mss`", self.name)
            self._abort = True
            return
        self.fps = _clamp(int(params.get("fps", 30)), 10, 60)
        self.quality = _clamp(float(params.get("quality", 1.0)), 0.4, 1.0)
        self.mode = "mirror" if params.get("mirror") else "normal"
        self.configure(params)

        self.buf = DelayBuffer()
        self.w = self.widget_class()
        r = self.ctx.target.rect()
        self.w.setGeometry(r.left(), r.top(), 1, 1)   # start tiny: nothing flashes while we wait for exclusion
        self.w.show()
        exclude_when_ready(self.w, self._on_excluded)

    def _on_excluded(self, ok):
        if self._stopped:
            return
        if not ok:
            log.error("%s cancelled: Windows would not hide the overlay from capture, so it would "
                      "capture itself. See the SetWindowDisplayAffinity warning above.", self.name)
            self._abort = True               # the manager sees done() and cleans us up
            return
        self._sync()                         # now grow to the full game window
        self.t0 = self._last_sync = time.monotonic()
        self._ready = True
        self._loop = CaptureLoop(lambda: self._shared["region"], lambda: self._shared["size"],
                                 self.buf, self.fps, self.mode)
        self._loop.start()
        self.on_ready()

    def tick(self, now):
        if self._abort or not self._ready:
            return
        if now - self._last_sync > 1.0:      # follow the emulator window
            self._sync()
            self._last_sync = now
        self.w.frame = self.buf.get(now, 0)
        self.update_view(now)
        self.w.update()

    def done(self):
        return self._abort

    def stop(self):
        self._stopped = True
        if self._loop is not None:
            self._loop.stop()
        if self.w is not None:
            self.w.close()

    def _sync(self):
        self.w.setGeometry(self.ctx.target.rect())
        l, t, r, b = self.ctx.target.physical()
        q = self.quality
        self._shared = {"region": (l, t, r - l, b - t),
                        "size": (max(1, int((r - l) * q)), max(1, int((b - t) * q)))}

    # ---- for subclasses ----
    def configure(self, params): ...
    def on_ready(self): ...
    def update_view(self, now): ...
