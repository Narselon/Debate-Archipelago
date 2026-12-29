"""Fire a mutator in a running overlay through the Archipelago server (a 'Bounce' packet), so mutators don't
need to be items in the apworld.
  python tools/send_mutator.py --server archipelago.gg:38281 --slot Jon --game "Pokemon Red and Blue" "Mutator: Blinds"
  python tools/send_mutator.py --game "Pokemon Red and Blue" --list          (show the mutator names)
Anyone who can connect to the slot can send one; the overlay connected to the same slot fires it."""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import uuid
from pathlib import Path

import websockets

ROOT = Path(__file__).resolve().parent
if not (ROOT / "games").exists():      # saved in tools/ rather than next to main.py
    ROOT = ROOT.parent
sys.path.insert(0, str(ROOT))

from listener import AP_VERSION, describe_refusal  # noqa: E402


async def _talk(ws, slot, game, password, name) -> bool:
    async for raw in ws:
        for msg in json.loads(raw):
            cmd = msg.get("cmd")
            if cmd == "RoomInfo":
                await ws.send(json.dumps([{"cmd": "Connect", "password": password, "game": game, "name": slot,
                                           "uuid": str(uuid.uuid4()), "version": AP_VERSION, "items_handling": 0,
                                           "tags": ["TrapOverlay"], "slot_data": False}]))
            elif cmd == "ConnectionRefused":
                raise RuntimeError(describe_refusal(msg.get("errors")))
            elif cmd == "Connected":
                await ws.send(json.dumps([{"cmd": "Bounce", "tags": ["TrapOverlay"], "data": {"mutator": name}}]))
                await asyncio.sleep(0.3)             # let the server relay it before we hang up
                return True
    return False


async def send_mutator(server: str, slot: str, game: str, password, name: str, timeout: float = 10.0) -> bool:
    urls = [server] if "://" in server else [f"wss://{server}", f"ws://{server}"]
    err = None
    for url in urls:
        try:
            async with websockets.connect(url, max_size=None) as ws:
                return await asyncio.wait_for(_talk(ws, slot, game, password, name), timeout)
        except (OSError, websockets.InvalidHandshake, websockets.InvalidMessage) as e:
            err = e
    raise err or RuntimeError("could not connect")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mutator", nargs="?", help='profile entry name, e.g. "Mutator: Blinds"')
    ap.add_argument("--server")
    ap.add_argument("--slot")
    ap.add_argument("--game", required=True)
    ap.add_argument("--password")
    ap.add_argument("--profiles", default="games")
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args()

    from profiles import load_profile
    profile = load_profile(args.game, args.profiles)
    if args.list or not args.mutator:
        print("\n".join(profile.effects))
        return
    if not (args.server and args.slot):
        ap.error("--server and --slot are required to send")
    from profiles import find_entry
    key, candidates = find_entry(args.mutator, profile.effects)
    if key is None:
        print(f"warning: {args.mutator!r} {'matches several' if candidates else 'is not in the profile'}; "
              f"{'candidates' if candidates else 'known'}: {', '.join(candidates or profile.effects)}")
    elif key != args.mutator:
        print(f"({args.mutator!r} -> {key!r})")
    try:
        ok = asyncio.run(send_mutator(args.server, args.slot, args.game, args.password, args.mutator))
    except RuntimeError as e:
        sys.exit(f"error: {e}")
    except (asyncio.TimeoutError, TimeoutError):
        sys.exit("error: timed out waiting for the server")
    except (OSError, websockets.exceptions.WebSocketException) as e:
        sys.exit(f"error: could not reach the server ({e}). Is it running, and is --server right?")
    print("sent" if ok else "could not send")


if __name__ == "__main__":
    main()