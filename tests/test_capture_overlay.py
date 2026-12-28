import time

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QRect  # noqa: E402
from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

import capture_overlay  # noqa: E402
from capture_overlay import CaptureOverlayEffect  # noqa: E402

_app = QApplication.instance() or QApplication([])


class FakeTarget:
    def rect(self): return QRect(0, 0, 400, 300)
    def physical(self): return (0, 0, 400, 300)
    def hwnd(self): return 1234


class FakeLoop:
    started = stopped = False
    last_kwargs = None
    def __init__(self, *a, **k): FakeLoop.started = FakeLoop.stopped = False; FakeLoop.last_kwargs = k
    def start(self): FakeLoop.started = True
    def stop(self): FakeLoop.stopped = True


class Widget(QWidget):
    frame = None


class Demo(CaptureOverlayEffect):
    name = "demo"
    widget_class = Widget
    views = ready_calls = 0
    def configure(self, params): self.cfg = params
    def on_ready(self): Demo.ready_calls += 1
    def update_view(self, now): Demo.views += 1


def picture(color):
    img = QImage(8, 8, QImage.Format.Format_RGB32)
    img.fill(color)
    return img


def make(monkeypatch, streaming=False):
    callbacks = []
    FakeLoop.started = FakeLoop.stopped = False      # class-level flags: reset between tests
    monkeypatch.setattr(capture_overlay, "_have_mss", lambda: True)
    monkeypatch.setattr(capture_overlay, "stream_visible", lambda: streaming)
    monkeypatch.setattr(capture_overlay, "CaptureLoop", FakeLoop)
    monkeypatch.setattr(capture_overlay, "exclude_when_ready", lambda w, cb: callbacks.append(cb))
    Demo.views = Demo.ready_calls = 0
    fx = Demo(type("Ctx", (), {"target": FakeTarget()})())
    fx.start({"fps": 99, "quality": 0.1})
    return fx, callbacks


def test_nothing_is_captured_until_exclusion_succeeds_and_overlay_grows_on_first_frame(monkeypatch):
    fx, cbs = make(monkeypatch)
    assert not FakeLoop.started and not fx.done()
    fx.tick(1.0)                                   # ignored while waiting
    assert Demo.views == 0
    cbs[0](True)
    assert FakeLoop.started and fx.fps == 60 and fx.quality == 0.4     # params clamped
    now = time.monotonic()
    fx.tick(now)                                   # started, but no picture yet: stays a 1x1 window
    assert Demo.views == 0 and fx.w.width() == 1
    fx.buf.push(now - 1, picture(0xFF336699))
    fx.tick(now)
    assert Demo.ready_calls == 1 and Demo.views == 1 and fx.w.width() == 400   # grew to the game window
    fx.stop()
    assert FakeLoop.stopped


def test_cancels_itself_when_exclusion_is_refused(monkeypatch):
    fx, cbs = make(monkeypatch)
    cbs[0](False)
    assert fx.done() and not FakeLoop.started
    fx.stop()                                      # must be safe


def test_stopping_before_exclusion_result_is_harmless(monkeypatch):
    fx, cbs = make(monkeypatch)
    fx.stop()
    cbs[0](True)
    assert not FakeLoop.started


def test_missing_mss_aborts_cleanly(monkeypatch):
    monkeypatch.setattr(capture_overlay, "_have_mss", lambda: False)
    monkeypatch.setattr(capture_overlay, "stream_visible", lambda: False)
    fx = Demo(type("Ctx", (), {"target": FakeTarget()})())
    fx.start({})
    assert fx.done()
    fx.stop()


def test_cancels_if_no_picture_ever_arrives(monkeypatch):
    fx, cbs = make(monkeypatch)
    cbs[0](True)
    fx.tick(time.monotonic() + 10)
    assert fx.done() and Demo.views == 0


def test_stream_mode_reads_the_emulator_window_and_rejects_black_frames(monkeypatch):
    fx, cbs = make(monkeypatch, streaming=True)
    cbs[0](True)
    assert FakeLoop.last_kwargs["hwnd_fn"]() == 1234          # window backend, pointed at the emulator
    now = time.monotonic()
    fx.buf.push(now - 1, picture(0xFF000000))                 # an unreadable window comes back all black
    fx.tick(now)
    assert Demo.views == 0 and not fx.done() and fx.w.width() == 1     # not shown to the player
    fx.tick(now + 10)
    assert fx.done()                                          # gave up with an error instead of a black screen


def test_stream_mode_accepts_a_real_picture(monkeypatch):
    fx, cbs = make(monkeypatch, streaming=True)
    cbs[0](True)
    now = time.monotonic()
    fx.buf.push(now - 1, picture(0xFF204060))
    fx.tick(now)
    assert Demo.views == 1 and not fx.done()


def test_screen_mode_uses_no_window_handle(monkeypatch):
    fx, cbs = make(monkeypatch, streaming=False)
    cbs[0](True)
    assert FakeLoop.last_kwargs["hwnd_fn"] is None
