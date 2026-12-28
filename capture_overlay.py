"""Base for effects that cover the game with a redrawn copy of it (rotate, scroll).
The real window keeps running unchanged underneath, so inputs are unaffected.
Normally the overlay is hidden from screen capture (otherwise it would capture itself); in stream mode it stays
visible to NDI/OBS and the game's picture is read straight from the emulator window instead.
The overlay stays a 1x1 window until the first usable frame arrives, so the player never sees a black flash,
and the effect cancels itself with a clear message if no frame arrives."""
from __future__ import annotations

import logging
import time

from capture import CaptureLoop, looks_black
from delaybuf import DelayBuffer
from manager import Effect
from overlay import exclude_when_ready, stream_visible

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
    FIRST_FRAME_TIMEOUT = 3.0

    def start(self, params):
        self._abort = self._ready = self._stopped = self._visible = False
        self._loop = self.w = None
        self.window_backend = stream_visible()
        if not self.window_backend and not _have_mss():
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
        self.w.setGeometry(r.left(), r.top(), 1, 1)   # start tiny: nothing flashes while we wait
        self.w.show()
        exclude_when_ready(self.w, self._on_excluded)

    def _on_excluded(self, ok):
        if self._stopped:
            return
        if not ok:
            self._fail("Windows would not hide the overlay from capture, so it would capture itself. See the "
                       "SetWindowDisplayAffinity warning above (or try stream_visible: true).")
            return
        self._update_shared()
        self._ready_at = time.monotonic()
        self._loop = CaptureLoop(lambda: self._shared["region"], lambda: self._shared["size"],
                                 self.buf, self.fps, self.mode,
                                 hwnd_fn=(lambda: self._shared["hwnd"]) if self.window_backend else None)
        self._loop.start()
        self._ready = True

    def tick(self, now):
        if self._abort or not self._ready:
            return
        if not self._visible:                  # waiting for the first usable frame
            frame = self.buf.get(now, 0)
            if frame is None or (self.window_backend and looks_black(frame)):
                if now - self._ready_at > self.FIRST_FRAME_TIMEOUT:
                    if self.window_backend:
                        self._fail("got no usable picture from the emulator window (is it running, and does "
                                   "window_match.process match it? Run tools/window_capture_check.py; some "
                                   "emulators can't be read this way, then use stream_visible: false)")
                    else:
                        self._fail("got no picture from screen capture")
                return
            self._visible = True
            self._sync()                       # grow to the full game window
            self.t0 = self._last_sync = now
            self.on_ready()
        if now - self._last_sync > 1.0:        # follow the emulator window
            self._sync()
            self._last_sync = now
        self.w.frame = self.buf.get(now, 0)
        self.update_view(now)
        self.w.update()

    def _fail(self, why):
        log.error("%s cancelled: %s", self.name, why)
        self._abort = True                     # the manager sees done() and cleans us up

    def done(self):
        return self._abort

    def stop(self):
        self._stopped = True
        if self._loop is not None:
            self._loop.stop()
        if self.w is not None:
            self.w.close()

    def _update_shared(self):
        l, t, r, b = self.ctx.target.physical()
        q = self.quality
        self._shared = {"region": (l, t, r - l, b - t),
                        "size": (max(1, int((r - l) * q)), max(1, int((b - t) * q))),
                        "hwnd": self.ctx.target.hwnd() if self.window_backend else None}

    def _sync(self):
        self.w.setGeometry(self.ctx.target.rect())
        self._update_shared()

    # ---- for subclasses ----
    def configure(self, params): ...
    def on_ready(self): ...
    def update_view(self, now): ...