import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from overlay import prepare  # noqa: E402


_app = QApplication.instance() or QApplication([])   # module-level so it isn't garbage-collected mid-test


def flags(**kw):
    w = QWidget()
    prepare(w, **kw)
    return w


def test_click_through_flag_is_optional():
    T = Qt.WindowType.WindowTransparentForInput
    assert flags(click_through=True).windowFlags() & T
    assert not (flags(click_through=False).windowFlags() & T)


def test_overlays_never_take_focus():
    F = Qt.WindowType.WindowDoesNotAcceptFocus
    assert flags(click_through=False).windowFlags() & F
    assert flags(click_through=True).windowFlags() & F


import time  # noqa: E402

import overlay  # noqa: E402

FAST = (0, 1, 1, 1, 1, 1)


def pump(cond, timeout=3.0):
    end = time.time() + timeout
    while not cond() and time.time() < end:
        _app.processEvents()
        time.sleep(0.005)


def test_exclusion_is_retried_until_accepted(monkeypatch):
    calls, results = [], iter([False, False, True])
    monkeypatch.setattr(overlay, "exclude_from_capture", lambda w, log_failure=False: calls.append(log_failure) or next(results))
    w = QWidget(); w.show()
    done = []
    overlay.exclude_when_ready(w, done.append, FAST)
    pump(lambda: done)
    assert done == [True] and calls == [False, False, False]


def test_exclusion_gives_up_and_only_logs_the_last_failure(monkeypatch):
    calls = []
    monkeypatch.setattr(overlay, "exclude_from_capture", lambda w, log_failure=False: calls.append(log_failure) or False)
    w = QWidget(); w.show()
    done = []
    overlay.exclude_when_ready(w, done.append, FAST)
    pump(lambda: done)
    assert done == [False] and len(calls) == 6 and calls[-1] is True and not any(calls[:-1])


def test_closed_window_stops_retrying_quietly(monkeypatch):
    calls = []
    monkeypatch.setattr(overlay, "exclude_from_capture", lambda w, log_failure=False: calls.append(1) or False)
    w = QWidget(); w.show(); w.close()
    done = []
    overlay.exclude_when_ready(w, done.append, FAST)
    pump(lambda: done, timeout=0.3)
    assert done == [] and calls == []


def test_restack_raises_in_layer_order_only_when_needed():
    raised = []

    class Rec(QWidget):
        def raise_(self):
            raised.append(self.overlay_layer)

    ws = []
    for layer in (3, 0, 2):
        w = Rec(); w.overlay_layer = layer; w.show(); ws.append(w)
    overlay._last_order = None
    overlay.restack()
    assert raised == [0, 2, 3]                       # lowest first, so the highest ends up on top
    overlay.restack()
    assert raised == [0, 2, 3]                       # nothing changed: windows left alone
    ws[1].close()
    overlay.restack()
    assert raised[3:] == [2, 3]                      # a window went away: order re-applied to the rest


def test_default_layers():
    assert flags(translucent=True).overlay_layer == 3     # blinds-style windows sit on top
    assert flags(translucent=False).overlay_layer == 1
    assert flags(translucent=False, layer=0).overlay_layer == 0


def test_stream_mode_keeps_overlays_visible_to_capture_and_listed(monkeypatch):
    T = Qt.WindowType.Tool
    overlay.set_stream_visible(False)
    assert flags().windowType() == T                        # normal: tool windows, hidden from capture
    assert overlay.exclude_from_capture(flags()) is True
    try:
        overlay.set_stream_visible(True)
        assert overlay.stream_visible()
        w = flags()
        assert w.windowType() != T                          # stays listed so NDI/OBS pickers can offer it
        assert w.windowTitle().startswith("Trap Overlay")
        monkeypatch.setattr(overlay.sys, "platform", "win32")
        assert overlay.exclude_from_capture(w) is True      # and the Windows API is never asked to hide it
    finally:
        overlay.set_stream_visible(False)