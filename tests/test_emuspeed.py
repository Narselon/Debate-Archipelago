import re

from emuspeed import SpeedController, lua_script


class Clock:
    def __init__(self): self.t = 100.0
    def __call__(self): return self.t


def make(tmp_path, base=100, **kw):
    clk = Clock()
    wall = {"t": 5000.0}
    c = SpeedController(tmp_path / "s" / "speed.txt", tmp_path / "s" / "speed.ack", base, clock=clk,
                        wall=lambda: wall["t"], **kw)
    return c, clk, wall


def written(c):
    pct, seq = c.control_path.read_text().split()
    return int(pct), int(seq)


def test_factors_multiply_and_clamp(tmp_path):
    c, clk, _ = make(tmp_path)
    c.set_factor("speed_up", 2.0)
    assert c.percent() == 200
    clk.t += 1; c.set_factor("speed_down", 0.5)
    assert c.percent() == 100                      # they cancel
    clk.t += 1; c.set_factor("speed_up", 4.0); c.set_factor("speed_down", 1.0)
    assert c.percent() == 400
    c.set_factor("speed_up", 10.0)
    assert c.percent() == 1000                     # beyond 4x is fine now
    c.set_factor("speed_up", 64.0)
    assert c.percent() == 1600                     # default ceiling
    c.factors.clear(); c.set_factor("speed_down", 0.01)
    assert c.percent() == 25                       # floored


def test_max_speed_is_configurable_up_to_bizhawks_limit(tmp_path):
    c, *_ = make(tmp_path, max_percent=800)
    c.set_factor("speed_up", 64.0)
    assert c.percent() == 800
    c, *_ = make(tmp_path, max_percent=6400)
    c.set_factor("speed_up", 64.0)
    assert c.percent() == 6400
    c, *_ = make(tmp_path, max_percent=99999)
    c.set_factor("speed_up", 64.0)
    assert c.percent() == 6400                     # never above BizHawk's own limit


def test_base_speed_is_respected(tmp_path):
    c, clk, _ = make(tmp_path, base=150)
    c.set_factor("speed_down", 0.5)
    assert c.percent() == 75


def test_file_format_atomic_and_seq_increases(tmp_path):
    c, clk, _ = make(tmp_path)
    c.set_factor("speed_up", 2.0)
    assert written(c) == (200, 1)
    assert not list(c.control_path.parent.glob("*.tmp"))
    clk.t += 1; c.release("speed_up")
    assert written(c) == (100, 2)                  # release publishes the base speed immediately


def test_ramp_is_rate_limited_and_heartbeat_repeats(tmp_path):
    c, clk, _ = make(tmp_path)
    c.set_factor("speed_up", 1.2)
    n = c.seq
    clk.t += 0.02; c.set_factor("speed_up", 1.3)          # too soon: skipped
    assert c.seq == n
    clk.t += 0.2; c.set_factor("speed_up", 1.3)           # fine
    assert c.seq == n + 1
    clk.t += 0.5; c.set_factor("speed_up", 1.3)           # unchanged, < 1s: no heartbeat yet
    assert c.seq == n + 1
    clk.t += 0.6; c.set_factor("speed_up", 1.3)           # unchanged, >= 1s: heartbeat (seq moves, speed same)
    assert c.seq == n + 2 and written(c)[0] == 130


def test_nothing_written_if_nothing_ever_happened(tmp_path):
    c, clk, _ = make(tmp_path)
    c.reset()                                      # exit hook on a quiet run must not create files
    assert not c.control_path.exists()


def test_reset_restores_base_after_effects(tmp_path):
    c, clk, _ = make(tmp_path)
    c.set_factor("speed_up", 2.0)
    clk.t += 1; c.reset()
    assert written(c)[0] == 100


def test_bridge_alive_uses_ack_age(tmp_path):
    c, clk, wall = make(tmp_path)
    assert not c.bridge_alive()
    c.ack_path.parent.mkdir(parents=True, exist_ok=True)
    c.ack_path.write_text("4995 100\n")
    assert c.bridge_alive()
    wall["t"] += 60
    assert not c.bridge_alive()


def test_lua_script_has_paths_and_base(tmp_path):
    text = lua_script(tmp_path / "c.txt", tmp_path / "a.txt", 125)
    assert "local BASE    = 125" in text
    assert "\\" not in re.search(r'local CONTROL = "(.*)"', text).group(1)      # forward slashes only
    assert "client.speedmode" in text and "@" not in text


def test_ack_reports_age_and_reported_speed(tmp_path, caplog):
    c, clk, wall = make(tmp_path)
    assert c.ack() is None
    c.ack_path.parent.mkdir(parents=True, exist_ok=True)
    c.ack_path.write_text("4990 200\n")
    age, pct = c.ack()
    assert age == 10 and pct == 200
    c.ack_path.write_text("garbage")
    assert c.ack() is None


def test_missing_script_warns_once_with_instructions(tmp_path, caplog):
    c, clk, wall = make(tmp_path)
    with caplog.at_level("WARNING", logger="overlay.speed"):
        assert c.check_bridge() is False
        assert c.check_bridge() is False
    assert len(caplog.records) == 1
    msg = caplog.records[0].getMessage()
    assert "never reported in" in msg and "Lua Console" in msg and "speed_check.py" in msg