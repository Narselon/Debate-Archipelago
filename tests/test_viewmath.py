from viewmath import envelope, rotated_fit_scale, smoothstep, zoom_view


def test_smoothstep_bounds():
    assert smoothstep(-1) == 0 and smoothstep(2) == 1 and smoothstep(0.5) == 0.5


def test_envelope_eases_in_and_out():
    assert envelope(0, 20, 2) == 0
    assert 0 < envelope(1, 19, 2) < 1
    assert envelope(10, 10, 2) == 1
    assert envelope(19, 1, 2) < 1 and envelope(20, 0, 2) == 0
    assert envelope(0, 0, 0) == 1                        # ease 0 = instant on/off


def test_zoom_view_centres_on_focus():
    # 2x zoom of a 1920x1080 screen shows a 960x540 area; centred on (960, 540) it starts at (480, 270)
    assert zoom_view(1920, 1080, 2.0, 960, 540) == (480, 270)


def test_zoom_view_never_leaves_screen():
    assert zoom_view(1920, 1080, 2.0, 0, 0) == (0, 0)
    assert zoom_view(1920, 1080, 2.0, 1920, 1080) == (960, 540)
    assert zoom_view(1920, 1080, 1.0, 500, 500) == (0, 0)


def test_rotated_fit_scale():
    assert abs(rotated_fit_scale(960, 720, 0, 960, 720) - 1) < 1e-9
    assert abs(rotated_fit_scale(960, 720, 180, 960, 720) - 1) < 1e-9
    assert abs(rotated_fit_scale(960, 720, 90, 960, 720) - 0.75) < 1e-9     # 4:3 on its side letterboxes
    assert rotated_fit_scale(500, 500, 45, 500, 500) < 0.75                 # diagonal needs ~0.707


from viewmath import ScrollPath, parse_axis, tile_origins  # noqa: E402
import pytest  # noqa: E402


def test_parse_axis():
    assert parse_axis("horizontal") == (True, False)
    assert parse_axis("V") == (False, True)
    assert parse_axis("both") == (True, True)
    with pytest.raises(ValueError):
        parse_axis("sideways")


def test_tile_origins_wrap():
    assert tile_origins(0.0, 800) == [0.0]                         # aligned: one copy is enough
    assert tile_origins(0.25, 800) == [-600.0, 200.0]              # two copies cover the window
    assert tile_origins(1.25, 800) == tile_origins(0.25, 800)      # wraps every whole width
    assert tile_origins(-0.25, 800) == [-200.0, 600.0]


def run_path(path, total, dt=0.016):
    t, out = 0.0, []
    while t < total:
        out.append(path.step(t, total - t, dt))
        t += dt
    out.append(path.step(total, 0.0, dt))
    return out


def test_scroll_path_speed_and_clean_finish():
    vals = run_path(ScrollPath(speed=0.2, offset=0.0, ease=0), 5.0)
    assert abs(vals[-1] - 1.0) < 0.02                              # 0.2 widths/s for 5 s, no easing
    vals = run_path(ScrollPath(speed=0.15, offset=0.0, ease=1.5), 20.0)
    assert abs(vals[-1] - round(vals[-1])) < 1e-9                  # ends on a whole width: picture lines up
    steps = [abs(b - a) for a, b in zip(vals, vals[1:])]
    assert max(steps) < 0.01                                       # never jumps (0.15 w/s * 16 ms = 0.0024)


def test_scroll_path_static_offset_eases_in_and_back():
    vals = run_path(ScrollPath(speed=0.0, offset=0.5, ease=1.5), 10.0)
    assert vals[0] == 0.0 and abs(max(vals) - 0.5) < 1e-6
    assert abs(vals[-1] - round(vals[-1])) < 1e-9                  # glides to the nearest whole width (0.5 -> 0 or 1)


from viewmath import bounce_position, pip_position  # noqa: E402


def test_bounce_position_reflects_off_both_ends():
    assert bounce_position(0, 10, 5, 0, 100) == 50                  # straight travel
    assert bounce_position(0, 10, 12, 0, 100) == 80                 # hit 100 at t=10, now coming back
    assert bounce_position(0, 10, 20, 0, 100) == 0                  # full lap
    assert bounce_position(100, -10, 3, 0, 100) == 70               # starts at the far end moving down
    assert bounce_position(5, 10, 3, 7, 7) == 7                     # empty range: pinned


def test_bounce_position_always_inside_range():
    for p0 in (0, 33, 100):
        for v in (-37.5, 12, 250):
            for k in range(200):
                assert 0 <= bounce_position(p0, v, k * 0.173, 0, 100) <= 100


def test_pip_position_corners_and_bounce():
    # window (100, 50, 1000, 600), 200x100 picture, margin 16
    assert pip_position(100, 50, 1000, 600, 200, 100, "tl") == (116, 66)
    assert pip_position(100, 50, 1000, 600, 200, 100, "br") == (884, 534)
    assert pip_position(100, 50, 1000, 600, 200, 100, "br", 16, 0.0, 0.1) == (884, 534)      # starts in its corner
    x, y = pip_position(100, 50, 1000, 600, 200, 100, "br", 16, 1.0, 0.1)
    assert x < 884 and y < 534                                                              # drifts away from it
    for k in range(300):
        x, y = pip_position(100, 50, 1000, 600, 200, 100, "tr", 16, k * 0.21, 0.37)
        assert 116 <= x <= 884 and 66 <= y <= 534                                           # never leaves the window