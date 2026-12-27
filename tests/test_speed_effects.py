import pytest

pytest.importorskip("PySide6")

import speed  # noqa: E402
from speed import SpeedDownEffect, SpeedUpEffect  # noqa: E402


class FakeSpeed:
    def __init__(self): self.calls, self.alive_checks = [], 0
    def set_factor(self, name, f): self.calls.append(("set", name, round(f, 4)))
    def release(self, name): self.calls.append(("release", name))
    def check_bridge(self): self.alive_checks += 1; return True


class Ctx:
    def __init__(self, sp): self.speed = sp


@pytest.fixture
def clock(monkeypatch):
    t = {"now": 1000.0}
    monkeypatch.setattr(speed.time, "monotonic", lambda: t["now"])
    return t


def test_speed_up_ramps_in_holds_and_eases_out(clock):
    sp = FakeSpeed()
    fx = SpeedUpEffect(Ctx(sp))
    fx.ends_at = 1010.0
    fx.start({"factor": 2.0, "ease": 2.0})
    assert sp.calls[-1] == ("set", "speed_up", 1.0) and sp.alive_checks == 1     # starts from normal speed
    fx.tick(1005.0)
    assert sp.calls[-1] == ("set", "speed_up", 2.0)                              # holding
    fx.tick(1009.0)
    assert 1.0 < sp.calls[-1][2] < 2.0                                           # easing back out
    fx.tick(1010.0)
    assert sp.calls[-1][2] == 1.0                                                # normal again when it ends
    fx.stop()
    assert sp.calls[-1] == ("release", "speed_up")


def test_defaults_and_clamps(clock):
    sp = FakeSpeed()
    up = SpeedUpEffect(Ctx(sp)); up.ends_at = 1100.0
    up.start({"ease": 0})
    assert sp.calls[-1] == ("set", "speed_up", 2.0)
    down = SpeedDownEffect(Ctx(sp)); down.ends_at = 1100.0
    down.start({"ease": 0})
    assert sp.calls[-1] == ("set", "speed_down", 0.5)
    wrong = SpeedUpEffect(Ctx(sp)); wrong.ends_at = 1100.0
    wrong.start({"factor": 0.5, "ease": 0})            # 'speed up' can't slow things down
    assert sp.calls[-1][2] == 1.1
    crazy = SpeedDownEffect(Ctx(sp)); crazy.ends_at = 1100.0
    crazy.start({"factor": 0.01, "ease": 0})
    assert sp.calls[-1][2] == 0.25


def test_without_a_controller_the_effect_ends_immediately(clock):
    fx = SpeedUpEffect(Ctx(None))
    fx.start({})
    assert fx.done()
    fx.stop()                                           # must be safe


def test_large_factors_and_max_keyword(clock):
    sp = FakeSpeed()
    big = SpeedUpEffect(Ctx(sp)); big.ends_at = 1100.0
    big.start({"factor": 8.0, "ease": 0})
    assert sp.calls[-1][2] == 8.0
    top = SpeedUpEffect(Ctx(sp)); top.ends_at = 1100.0
    top.start({"factor": "max", "ease": 0})
    assert sp.calls[-1][2] == 64.0
    low = SpeedDownEffect(Ctx(sp)); low.ends_at = 1100.0
    low.start({"factor": "max", "ease": 0})
    assert sp.calls[-1][2] == 0.25
    absurd = SpeedUpEffect(Ctx(sp)); absurd.ends_at = 1100.0
    absurd.start({"factor": 1000, "ease": 0})
    assert sp.calls[-1][2] == 64.0


def test_ramp_is_geometric(clock):
    sp = FakeSpeed()
    fx = SpeedUpEffect(Ctx(sp)); fx.ends_at = 1100.0
    fx.start({"factor": 16.0, "ease": 2.0})
    fx.tick(1001.0)                                    # halfway through the ease-in
    assert abs(sp.calls[-1][2] - 4.0) < 1e-6           # 16 ** 0.5, not the linear 8.5