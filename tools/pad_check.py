"""Shows what the gamepad proxy sees and sends, so you can tell whether reverse_controls can work for you.
  python tools/pad_check.py --game "Pokemon Red and Blue" [--reverse] [--seconds 30]
Press buttons on your real controller. Every XInput slot is shown, so you can see WHICH one is your pad
(an idle or phantom pad can sit in X1). The proxy follows whichever real pad you are using; the virtual pad is the
one your emulator must be bound to. With --reverse the profile's reverse mapping is applied (what the trap does)."""
from __future__ import annotations

import argparse
import sys
import time
from ctypes import byref
from pathlib import Path

if sys.platform != "win32":
    print("Windows only.")
    sys.exit(0)

ROOT = Path(__file__).resolve().parent
if not (ROOT / "games").exists():      # saved in tools/ rather than next to main.py
    ROOT = ROOT.parent
sys.path.insert(0, str(ROOT))

from inputs import GamepadProxy, _State, _xinput, connected_slots  # noqa: E402
from profiles import load_profile  # noqa: E402
from remap import PadState, describe_pad, is_neutral  # noqa: E402


def read(slot):
    st = _State()
    if slot is None or _xinput().XInputGetState(slot, byref(st)) != 0:
        return None
    g = st.Gamepad
    return PadState(g.wButtons, g.bLeftTrigger, g.bRightTrigger, g.sThumbLX, g.sThumbLY, g.sThumbRX, g.sThumbRY)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--game", required=True)
    ap.add_argument("--profiles", default=str(ROOT / "games"))
    ap.add_argument("--reverse", action="store_true", help="apply the profile's reverse_controls mapping")
    ap.add_argument("--seconds", type=int, default=30)
    args = ap.parse_args()

    profile = load_profile(args.game, args.profiles)
    before = connected_slots()
    print(f"XInput slots in use before starting: {[f'X{i + 1}' for i in before] or 'none'}")
    print("(if you see more slots than controllers you own, another program or an older run of this overlay "
          "may still be holding a virtual pad)\n")
    try:
        proxy = GamepadProxy(profile.pad_index)
    except Exception as e:
        print(f"Could not create the virtual pad: {e}\nInstall the ViGEmBus driver and `pip install vgamepad`.")
        return
    proxy.start()
    time.sleep(1.5)
    virt = proxy.virtual_index
    print(f"virtual pad: {'NOT FOUND' if virt is None else f'X{virt + 1}'}   <- bind your emulator to this one")
    if args.reverse:
        if profile.reverse_pad is None:
            print("The profile has no reverse_controls buttons/axes, so there is nothing to reverse.")
        else:
            proxy.set_remap(profile.reverse_pad)
            print("reverse mapping ON (buttons/axes from the profile).")
    slots = [i for i in connected_slots()]
    print(f"\nPress buttons on your real controller for {args.seconds}s (Ctrl+C to stop):\n")

    responded, last = set(), None
    end = time.time() + args.seconds
    try:
        while time.time() < end:
            cols = []
            for i in slots:
                s = read(i)
                if s is not None and i != virt and not is_neutral(s):
                    responded.add(i)
                label = f"X{i + 1}" + (" (virtual)" if i == virt else "")
                cols.append(f"{label}: {describe_pad(s) if s else '(gone)':<22}")
            line = "  ".join(cols)
            if line != last:
                print(line)
                last = line
            time.sleep(0.03)
    except KeyboardInterrupt:
        pass
    proxy.stop()

    print()
    if not responded:
        print("None of the real slots reacted to your presses, so no controller is reaching XInput. DualShock, "
              "Switch and generic pads need Steam Input or DS4Windows to appear as Xbox pads. If you play on "
              "keyboard, set `input: keyboard` in the profile.")
    else:
        mine = ", ".join(f"X{i + 1}" for i in sorted(responded))
        print(f"Your controller is {mine}. The proxy follows it and mirrors it to the virtual pad "
              f"X{'?' if virt is None else virt + 1}.")
        print(f"In BizHawk (Config > Controllers) bind to the virtual pad and clear every X-binding for {mine}.")
        print("If the virtual column followed your presses (reversed with --reverse) but the game didn't, the "
              "emulator is still reading your real pad.")


if __name__ == "__main__":
    main()