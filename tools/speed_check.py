"""Checks the BizHawk speed bridge on its own (no overlay running, no game logic).
  python tools/speed_check.py              show what the Lua script inside BizHawk reports
  python tools/speed_check.py --watch      keep showing it (Ctrl+C to stop)
  python tools/speed_check.py --try 200    ask BizHawk for 200% for ~10 seconds, then put it back
Options: --base N  your normal BizHawk speed in percent (default 100)."""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if not (ROOT / "games").exists():      # saved in tools/ rather than next to main.py
    ROOT = ROOT.parent
sys.path.insert(0, str(ROOT))

from emuspeed import SpeedController  # noqa: E402


def status(c: SpeedController) -> str:
    a = c.ack()
    try:
        control = c.control_path.read_text().strip() or "(empty)"
    except OSError:
        control = "(no control file yet)"
    if a is None:
        script = ("NOT running: it has never written its ack file. Load the ROM, keep it unpaused, then in BizHawk "
                  "open lua/trap_overlay_speed.lua (Tools > Lua Console > Script > Open Script).")
    elif a[0] > 15:
        script = (f"last heard {a[0]:.0f}s ago (script stopped, game paused, or BizHawk closed); "
                  f"it last reported {a[1]}%")
    else:
        script = f"running; BizHawk speed is {a[1]}% (heard {a[0]:.0f}s ago)"
    return f"script: {script}\ncontrol file: {control}"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--watch", action="store_true")
    ap.add_argument("--try", dest="try_percent", type=int, metavar="PERCENT")
    ap.add_argument("--base", type=int, default=100)
    args = ap.parse_args()

    c = SpeedController(ROOT / "state" / "bizhawk_speed.txt", ROOT / "state" / "bizhawk_speed.ack", args.base)
    print(f"watching {c.ack_path}\n")

    if args.try_percent:
        factor = args.try_percent / args.base
        print(f"asking BizHawk for {c.base * factor:.0f}% for 10 seconds...")
        for i in range(10):
            c.set_factor("speed_check", factor)         # repeated writes double as the heartbeat
            time.sleep(1.0)
            a = c.ack()
            print(f"  {i + 1:>2}s  script reports: {'nothing yet' if a is None else str(a[1]) + '%'}")
        c.release("speed_check")
        time.sleep(1.5)
        print("\nrestored to the base speed.\n" + status(c))
        return

    try:
        while True:
            print(status(c) + "\n")
            if not args.watch:
                return
            time.sleep(1.0)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()