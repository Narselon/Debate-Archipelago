"""Background capture loop shared by PiP, rotate and scroll. Frames are pushed into a DelayBuffer.
Two backends:
  screen  - grabs a screen region with mss. Our overlays must be hidden from capture, or they would capture
            themselves; that also hides them from NDI/OBS.
  window  - grabs the emulator window's own pixels (PrintWindow), whatever is drawn on top of it. Overlays can
            then stay visible to NDI/OBS ("stream visible" mode)."""
from __future__ import annotations

import contextlib
import ctypes
import logging
import sys
import threading
import time

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QImage

log = logging.getLogger("overlay.capture")


def _default_factory():
    import mss
    return (getattr(mss, "MSS", None) or mss.mss)()     # mss.mss is deprecated in newer releases


def looks_black(img, steps: int = 16) -> bool:
    """True if a grid of sample pixels is all pure black (what an unreadable window capture returns)."""
    w, h = img.width(), img.height()
    for y in range(0, h, max(1, h // steps)):
        for x in range(0, w, max(1, w // steps)):
            if img.pixel(x, y) & 0xFFFFFF:
                return False
    return True


class _Shot:
    __slots__ = ("width", "height", "bgra")

    def __init__(self, width, height, bgra):
        self.width, self.height, self.bgra = width, height, bgra


class _BitmapInfoHeader(ctypes.Structure):
    _fields_ = [("biSize", ctypes.c_uint32), ("biWidth", ctypes.c_int32), ("biHeight", ctypes.c_int32),
                ("biPlanes", ctypes.c_uint16), ("biBitCount", ctypes.c_uint16), ("biCompression", ctypes.c_uint32),
                ("biSizeImage", ctypes.c_uint32), ("biXPelsPerMeter", ctypes.c_int32),
                ("biYPelsPerMeter", ctypes.c_int32), ("biClrUsed", ctypes.c_uint32),
                ("biClrImportant", ctypes.c_uint32)]


class WindowGrabber:
    """Grabs one window's client area with PrintWindow(PW_CLIENTONLY | PW_RENDERFULLCONTENT). Unlike a screen
    grab it doesn't care what is drawn on top of the window (our overlays). Windows 8.1+."""

    def __init__(self):
        if sys.platform != "win32":
            raise RuntimeError("window capture needs Windows")
        from ctypes import wintypes
        self._wt = wintypes
        self.u = ctypes.WinDLL("user32", use_last_error=True)
        self.g = ctypes.WinDLL("gdi32", use_last_error=True)
        H = ctypes.c_void_p          # handles must stay 64-bit: ctypes' default int would truncate them
        self.u.GetClientRect.argtypes, self.u.GetClientRect.restype = [H, ctypes.POINTER(wintypes.RECT)], wintypes.BOOL
        self.u.GetDC.argtypes, self.u.GetDC.restype = [H], H
        self.u.ReleaseDC.argtypes, self.u.ReleaseDC.restype = [H, H], ctypes.c_int
        self.u.PrintWindow.argtypes, self.u.PrintWindow.restype = [H, H, wintypes.UINT], wintypes.BOOL
        self.g.CreateCompatibleDC.argtypes, self.g.CreateCompatibleDC.restype = [H], H
        self.g.CreateCompatibleBitmap.argtypes, self.g.CreateCompatibleBitmap.restype = [H, ctypes.c_int, ctypes.c_int], H
        self.g.SelectObject.argtypes, self.g.SelectObject.restype = [H, H], H
        self.g.DeleteObject.argtypes, self.g.DeleteObject.restype = [H], wintypes.BOOL
        self.g.DeleteDC.argtypes, self.g.DeleteDC.restype = [H], wintypes.BOOL
        self.g.GetDIBits.argtypes = [H, H, wintypes.UINT, wintypes.UINT, ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT]
        self.g.GetDIBits.restype = ctypes.c_int

    def grab(self, hwnd):
        rect = self._wt.RECT()
        if not self.u.GetClientRect(hwnd, ctypes.byref(rect)):
            return None
        w, h = rect.right - rect.left, rect.bottom - rect.top
        if w <= 0 or h <= 0:                 # minimised
            return None
        screen = self.u.GetDC(None)
        mem = self.g.CreateCompatibleDC(screen)
        bmp = self.g.CreateCompatibleBitmap(screen, w, h)
        old = self.g.SelectObject(mem, bmp)
        try:
            if not self.u.PrintWindow(hwnd, mem, 0x3):
                return None
            self.g.SelectObject(mem, old)     # GetDIBits wants the bitmap deselected
            old = None
            bmi = _BitmapInfoHeader(ctypes.sizeof(_BitmapInfoHeader), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)  # top-down BGRA
            buf = ctypes.create_string_buffer(w * h * 4)
            if not self.g.GetDIBits(mem, bmp, 0, h, buf, ctypes.byref(bmi), 0):
                return None
            return _Shot(w, h, buf.raw)
        finally:
            if old is not None:
                self.g.SelectObject(mem, old)
            self.g.DeleteObject(bmp)
            self.g.DeleteDC(mem)
            self.u.ReleaseDC(None, screen)


class CaptureLoop:
    """region_fn() -> (left, top, width, height) in physical pixels; size_fn() -> (w, h) of output frames;
    hwnd_fn() -> the emulator window handle, which selects the window backend (None = screen backend).
    All are called from the capture thread, so they must just read values the main thread keeps updated.
    mode: normal | mirror | flip"""

    def __init__(self, region_fn, size_fn, buf, fps=20, mode="normal", sct_factory=None, hwnd_fn=None):
        self.region_fn, self.size_fn, self.buf = region_fn, size_fn, buf
        self.fps, self.mode, self.hwnd_fn = fps, mode, hwnd_fn
        self._factory = sct_factory or _default_factory
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._thread.join(timeout=1.0)

    def _run(self):
        period, warned = 1.0 / self.fps, False
        window, sct = None, None
        try:
            if self.hwnd_fn is not None:
                window = WindowGrabber()
            else:
                sct = self._factory()
        except Exception as e:
            log.warning("screen capture unavailable: %s", e)
            return
        misses = 0
        with (sct if sct is not None else contextlib.nullcontext()):
            while not self._stop.is_set():
                t0 = time.monotonic()
                try:
                    pw, ph = self.size_fn()
                    if window is not None:
                        hwnd = self.hwnd_fn()
                        shot = window.grab(hwnd) if hwnd else None
                        if shot is None:
                            misses += 1
                            if misses >= int(3 * self.fps) and not warned:
                                warned = True
                                log.warning("no frames from the emulator window (is it running, visible and not "
                                            "minimised? does window_match.process match it?)")
                            self._stop.wait(period)
                            continue
                        misses = 0
                    else:
                        l, t, w, h = self.region_fn()
                        shot = sct.grab({"left": l, "top": t, "width": w, "height": h})
                    # .copy() detaches from the capture buffer (QImage doesn't own it)
                    img = QImage(shot.bgra, shot.width, shot.height, shot.width * 4,
                                 QImage.Format.Format_RGB32).copy()
                    if img.size() != QSize(pw, ph):
                        img = img.scaled(pw, ph, Qt.AspectRatioMode.IgnoreAspectRatio,
                                         Qt.TransformationMode.FastTransformation)
                    if self.mode == "mirror":
                        img = img.mirrored(True, False)
                    elif self.mode == "flip":
                        img = img.mirrored(False, True)
                    self.buf.push(t0, img)
                except Exception as e:
                    if not warned:
                        log.warning("capture failed: %s", e)
                        warned = True
                    time.sleep(0.5)
                self._stop.wait(max(0.0, period - (time.monotonic() - t0)))