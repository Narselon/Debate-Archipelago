"""Windows input glue: gamepad proxy (XInput in -> ViGEm virtual pad out) and keyboard remap."""
from __future__ import annotations

import ctypes
import logging
import threading
import time
from ctypes import byref, c_byte, c_short, c_ubyte, c_ulong, c_ushort

from remap import PadRemap, PadState, is_neutral

log = logging.getLogger("overlay.inputs")


class _Gamepad(ctypes.Structure):
    _fields_ = [("wButtons", c_ushort), ("bLeftTrigger", c_ubyte), ("bRightTrigger", c_ubyte),
                ("sThumbLX", c_short), ("sThumbLY", c_short), ("sThumbRX", c_short), ("sThumbRY", c_short)]


class _State(ctypes.Structure):
    _fields_ = [("dwPacketNumber", c_ulong), ("Gamepad", _Gamepad)]


def _xinput():
    try:
        return ctypes.windll.xinput1_4
    except OSError:
        return ctypes.windll.xinput9_1_0


def connected_slots() -> list:
    """XInput slots (0-3) that currently have a controller, real or virtual."""
    xi, st = _xinput(), _State()
    return [i for i in range(4) if xi.XInputGetState(i, byref(st)) == 0]


class GamepadProxy:
    """Always-on passthrough: reads the physical pad, writes a virtual Xbox 360 pad.
    Bind the emulator to the VIRTUAL pad (X2 if your real pad is X1) and clear its bindings for the real one,
    otherwise reversing the virtual pad changes nothing you can see.
    The real pad is found automatically (profile pad_index is just the first guess) and re-found if it is
    unplugged and plugged back in; the virtual pad is recognised as the slot that appeared when we created it."""

    def __init__(self, pad_index: int = 0, poll_hz: int = 250):
        import vgamepad as vg  # needs the ViGEmBus driver installed
        self._xi = _xinput()
        before = set(connected_slots())
        self.pad = vg.VX360Gamepad()
        self.pad.update()                      # some setups only show the new pad after a first report
        self.virtual_index = None
        for _ in range(20):                    # the new slot can take a moment to appear
            new = set(connected_slots()) - before
            if new:
                self.virtual_index = min(new)
                break
            time.sleep(0.05)
        self.preferred, self.period = pad_index, 1.0 / poll_hz
        self.index = None                      # physical slot being read right now (follows the active pad)
        self.remap: PadRemap | None = None
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._last = None

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()

    def set_remap(self, remap: PadRemap | None):
        self.remap = remap  # single reference swap; safe across threads
        if remap is not None:
            v = "?" if self.virtual_index is None else self.virtual_index + 1
            log.info("reverse controls on: your emulator must be bound to the VIRTUAL pad (X%s), with its "
                     "bindings for your real pad cleared, or nothing will visibly change", v)

    def _scan(self) -> list:
        """XInput slots that hold a real controller (not our own virtual one), preferred slot first."""
        st = _State()
        order = [self.preferred] + [j for j in range(4) if j != self.preferred]
        return [i for i in order if i != self.virtual_index and self._xi.XInputGetState(i, byref(st)) == 0]

    def _loop(self):
        st = _State()
        t_start, last_scan, warned = time.monotonic(), -1e9, False
        slots, announced = [], None
        while not self._stop.is_set():
            now = time.monotonic()
            if now - last_scan >= 1.0:           # querying empty slots is slow, so look for pads only once a second
                last_scan = now
                found = self._scan()
                if found != slots:
                    slots = found
                    v = "?" if self.virtual_index is None else f"X{self.virtual_index + 1}"
                    log.info("real controllers found in XInput slots: %s (virtual pad: %s)",
                             ", ".join(f"X{i + 1}" for i in slots) or "none", v)
                if not slots and not warned and now - t_start > 3:
                    warned = True
                    log.warning("no real controller found (XInput slots in use: %s). Plug it in, and note that "
                                "DualShock/Switch pads must appear as Xbox pads (Steam Input or DS4Windows). "
                                "If you play on keyboard, set `input: keyboard` in the profile instead.",
                                [i + 1 for i in connected_slots()] or "none")
            states = {}
            for i in slots:
                if self._xi.XInputGetState(i, byref(st)) == 0:
                    g = st.Gamepad
                    states[i] = PadState(g.wButtons, g.bLeftTrigger, g.bRightTrigger,
                                         g.sThumbLX, g.sThumbLY, g.sThumbRX, g.sThumbRY)
            if not states:
                last_scan = -1e9                 # pad vanished: look again right away
                time.sleep(0.05)
                continue
            # follow the pad that is actually being used: stay on the current one unless it is idle and
            # another one is active (so a phantom or idle pad in X1 can't hide the real one in X2)
            cur = states.get(self.index)
            if cur is None or is_neutral(cur):
                active = next((i for i in states if not is_neutral(states[i])), None)
                if active is not None:
                    self.index = active
                elif cur is None:
                    self.index = next(iter(states))
            if self.index != announced:
                announced = self.index
                v = "?" if self.virtual_index is None else self.virtual_index + 1
                log.info("reading the controller in XInput slot X%d. The virtual pad is X%s: bind the emulator to "
                         "X%s and clear its bindings for X%d.", self.index + 1, v, v, self.index + 1)
            s = states[self.index]
            r = self.remap
            if r is not None:
                s = r.apply(s)
            if s != self._last:
                rep = self.pad.report
                rep.wButtons, rep.bLeftTrigger, rep.bRightTrigger = s.buttons, s.lt, s.rt
                rep.sThumbLX, rep.sThumbLY, rep.sThumbRX, rep.sThumbRY = s.lx, s.ly, s.rx, s.ry
                self.pad.update()
                self._last = s
            time.sleep(self.period)


class KeyboardRemap:
    """Swallows physical keys and injects the mapped ones. Names: single characters or
    pynput Key names (left, right, up, down, space, shift, ctrl, ...)."""

    def __init__(self, keymap: dict):
        self.keymap = keymap
        self.listener = None
        self.held = set()

    def start(self):
        from pynput import keyboard
        ctl = keyboard.Controller()

        def vk(name):
            if len(name) == 1:
                return ctypes.windll.user32.VkKeyScanW(ord(name)) & 0xFF
            return getattr(keyboard.Key, name).value.vk

        def key(name):
            return name if len(name) == 1 else getattr(keyboard.Key, name)

        table = {vk(k): key(v) for k, v in self.keymap.items()}

        def filt(msg, data):
            if data.flags & 0x10:          # injected by us (or another tool): leave alone, avoids loops
                return True
            target = table.get(data.vkCode)
            if target is None:
                return True
            if msg in (0x100, 0x104):      # WM_KEYDOWN / WM_SYSKEYDOWN
                ctl.press(target)
                self.held.add(target)
            else:
                ctl.release(target)
                self.held.discard(target)
            self.listener.suppress_event()  # swallow the physical key
            return True

        self.listener = keyboard.Listener(win32_event_filter=filt)
        self.listener.start()
        self._ctl = ctl

    def stop(self):
        if self.listener:
            self.listener.stop()
        for k in list(self.held):          # don't leave remapped keys stuck down
            try:
                self._ctl.release(k)
            except Exception:
                pass
        self.held.clear()