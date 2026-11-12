"""Runs the generated BizHawk Lua script in a real Lua interpreter (lupa) with a fake `client`/`emu`."""
import pytest

lupa = pytest.importorskip("lupa")
from lupa import LuaRuntime  # noqa: E402

from emuspeed import lua_script  # noqa: E402


class Harness:
    def __init__(self, tmp_path, base=100):
        self.control, self.ack = tmp_path / "c.txt", tmp_path / "a.txt"
        self.script = lua_script(self.control, self.ack, base)
        self.calls, self.frame, self.t, self.hooks = [], 0, 1000, {}

    def run(self, frames):
        lua = LuaRuntime(unpack_returned_tuples=True)
        g, h = lua.globals(), self

        def frameadvance():
            h.frame += 1
            if h.frame in h.hooks:
                h.hooks[h.frame]()
            if h.frame >= frames:
                raise RuntimeError("stop")

        g.client = lua.table(speedmode=lambda p: h.calls.append(int(p)))
        g.emu = lua.table(frameadvance=frameadvance)
        g.console = lua.table(log=lambda s: None)
        g.os["time"] = lambda: h.t
        try:
            lua.execute(self.script)
        except Exception:
            if h.frame < frames:
                raise


def test_follows_the_control_file_and_restores_on_silence(tmp_path):
    h = Harness(tmp_path)
    h.control.write_text("200 5\n")                             # left over from an earlier run
    h.hooks[7] = lambda: h.control.write_text("200 6\n")        # overlay starts talking
    def go_quiet():
        h.t += 10                                               # no new seq for 10 s
    h.hooks[13] = go_quiet
    h.run(40)
    assert h.calls == [100, 200, 100]        # startup reset; stale file ignored; live 200; watchdog back to base
    assert h.ack.read_text().split()[0] == str(h.t)             # ack written for the Python side


def test_garbage_and_missing_files_are_ignored(tmp_path):
    h = Harness(tmp_path)
    h.hooks[3] = lambda: h.control.write_text("not a number\n")
    h.run(30)
    assert h.calls == [100]


def test_base_speed_is_used_for_startup_and_restore(tmp_path):
    h = Harness(tmp_path, base=150)
    h.hooks[2] = lambda: h.control.write_text("300 1\n")        # first value seen is treated as stale...
    h.hooks[8] = lambda: h.control.write_text("300 2\n")        # ...the overlay's next heartbeat makes it live
    h.hooks[20] = lambda: setattr(h, "t", h.t + 30)
    h.run(40)
    assert h.calls == [150, 300, 150]
