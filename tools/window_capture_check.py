"""Checks that the emulator window can be read directly (needed by stream-visible mode).
  python tools/window_capture_check.py --game "Pokemon Red and Blue"
Saves state/window_capture.png; open it: it should show the game, not a black or empty rectangle."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

if sys.platform != "win32":
    print("Windows only.")
    sys.exit(0)

ROOT = Path(__file__).resolve().parent
if not (ROOT / "games").exists():      # saved in tools/ rather than next to main.py
    ROOT = ROOT.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtGui import QImage  # noqa: E402

from capture import WindowGrabber, looks_black  # noqa: E402
from profiles import load_profile  # noqa: E402
from target import Target  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--game", required=True)
    ap.add_argument("--profiles", default=str(ROOT / "games"))
    args = ap.parse_args()

    profile = load_profile(args.game, args.profiles)
    hwnd = Target(profile.process).hwnd()
    if hwnd is None:
        print(f"No visible window found for process {profile.process!r}. Start the emulator first, and check "
              "window_match.process in the profile.")
        return
    shot = WindowGrabber().grab(hwnd)
    if shot is None:
        print("PrintWindow gave nothing (window minimised, or Windows refused). Restore the emulator window and retry.")
        return
    img = QImage(shot.bgra, shot.width, shot.height, shot.width * 4, QImage.Format.Format_RGB32).copy()
    out = ROOT / "state" / "window_capture.png"
    out.parent.mkdir(exist_ok=True)
    img.save(str(out))
    print(f"grabbed {shot.width}x{shot.height} from the emulator window -> {out}")
    if looks_black(img):
        print("RESULT: all black. Either the game screen really is black right now (try again with the game "
              "showing something), or this emulator renders in a way PrintWindow can't read. In that case leave "
              "stream_visible off.")
    else:
        print("RESULT: OK. Open the PNG to confirm it shows the game; stream-visible mode will work.")


if __name__ == "__main__":
    main()