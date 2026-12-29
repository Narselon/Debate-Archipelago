"""Minimal Archipelago client: second connection on the same slot, receives items,
turns profile-mapped items into effect requests. Runs in its own thread/event loop."""
from __future__ import annotations

import asyncio
import json
import logging
import re
import socket
import uuid
from pathlib import Path

import websockets

from profiles import find_entry

log = logging.getLogger("overlay.ap")
AP_VERSION = {"major": 0, "minor": 6, "build": 0, "class": "Version"}  # bump to match your server if refused


REFUSAL_HELP = {
    "InvalidPassword": "the room has a password: add --password <password> (the one players join with)",
    "InvalidSlot": "no slot with that name on this server (names are case-sensitive): check --slot",
    "InvalidGame": "that slot plays a different game: check --game (use the exact game name)",
    "IncompatibleVersion": "the server wants a different client version: change AP_VERSION in listener.py",
}


def describe_refusal(errors) -> str:
    parts = [f"{e} - {REFUSAL_HELP.get(e, 'see the Archipelago network protocol docs')}" for e in (errors or ["unknown"])]
    return "the server refused the connection: " + "; ".join(parts)


def describe_connection_error(exc, server: str) -> str:
    """Turn a low-level connection error into something a person can act on."""
    if isinstance(exc, ConnectionRefusedError) or getattr(exc, "winerror", None) == 1225:
        return (f"nothing is listening at {server} (connection refused). If this is an archipelago.gg room, it "
                "has probably closed or restarted: open the room page and use its CURRENT address and port. If "
                "you host the server yourself, start it first (localhost:38281 by default).")
    if isinstance(exc, socket.gaierror):
        return f"can't find the host in {server!r}: check the spelling of --server"
    if isinstance(exc, (TimeoutError, asyncio.TimeoutError)):
        return f"timed out reaching {server}: is it online, and is a firewall blocking it?"
    return str(exc) or exc.__class__.__name__


class APListener:
    def __init__(self, server, slot, game, password, profile, emit,
                 state_dir="state", skip_backlog=False):
        self.server, self.slot, self.game, self.password = server, slot, game, password
        self.profile, self.emit = profile, emit
        self.state_dir, self.skip_backlog = Path(state_dir), skip_backlog
        self.uuid = str(uuid.uuid4())
        self.seed = ""
        self.item_names: dict[int, str] = {}
        self._pending: list[tuple[int, list]] = []
        self._last: int | None = None

    async def run(self):
        log.info("connecting to %s as slot %r (%s)", self.server, self.slot, self.game)
        delay, fails, last = 2, 0, None
        while True:
            try:
                await self._connect()
                delay, fails = 2, 0
                log.info("connection closed; reconnecting")
            except Exception as e:
                fails += 1
                text = describe_connection_error(e, self.server)
                if fails == 1 or text != last or fails % 10 == 0:    # explain once, then stay quiet
                    log.warning("cannot connect (attempt %d, retrying every %ds): %s", fails, delay, text)
                else:
                    log.debug("cannot connect (attempt %d): %s", fails, text)
                last = text
            await asyncio.sleep(delay)
            delay = min(delay * 2, 30)

    async def _connect(self):
        urls = [self.server] if "://" in self.server else [f"wss://{self.server}", f"ws://{self.server}"]
        err = None
        for url in urls:
            try:
                async with websockets.connect(url, max_size=None, ping_timeout=None) as ws:
                    await self._session(ws)
                    return
            except (OSError, websockets.InvalidHandshake, websockets.InvalidMessage) as e:
                err = e
        raise err

    async def _session(self, ws):
        self._pending.clear()
        async for raw in ws:
            for msg in json.loads(raw):
                cmd = msg.get("cmd")
                if cmd == "RoomInfo":
                    self.seed = msg.get("seed_name", "")
                    await ws.send(json.dumps([
                        {"cmd": "GetDataPackage", "games": [self.game]},
                        {"cmd": "Connect", "password": self.password, "game": self.game,
                         "name": self.slot, "uuid": self.uuid, "version": AP_VERSION,
                         "items_handling": 0b111, "tags": ["TrapOverlay"], "slot_data": False},
                    ]))
                elif cmd == "ConnectionRefused":
                    raise RuntimeError(describe_refusal(msg.get("errors")))
                elif cmd == "Connected":
                    log.info("connected to slot %s", self.slot)
                elif cmd == "DataPackage":
                    table = msg["data"]["games"].get(self.game, {}).get("item_name_to_id", {})
                    self.item_names = {v: k for k, v in table.items()}
                    self._check_profile(table)
                    self._flush()
                elif cmd == "Bounced":
                    self._on_bounce(msg)
                elif cmd == "ReceivedItems":
                    self._pending.append((msg["index"], msg["items"]))
                    if self.item_names:  # items can arrive before the data package
                        self._flush()

    def _check_profile(self, table):
        """Tell the player about profile entries the server can never send."""
        unknown = [n for n in self.profile.effects if n not in table]
        typos = [n for n in unknown if not n.lower().startswith("mutator")]
        mutators = [n for n in unknown if n.lower().startswith("mutator")]
        if typos:
            log.warning("profile entries that are not items in %s (typo?): %s", self.game, ", ".join(typos))
        if mutators:
            log.info("%d mutator(s) are not items in %s; fire them with tools/send_mutator.py (or custom items "
                     "if your world has them)", len(mutators), self.game)

    def _on_bounce(self, msg):
        """A 'Bounce' with tag TrapOverlay and data {"mutator": "<profile entry name>"} fires that mutator."""
        if "TrapOverlay" not in (msg.get("tags") or []):
            return
        name = (msg.get("data") or {}).get("mutator")
        key, candidates = find_entry(name, self.profile.effects)
        if key is None:
            if candidates:
                log.warning("bounce asked for %r, which matches several mutators: %s", name, ", ".join(candidates))
            else:
                log.warning("bounce asked for unknown mutator %r (known: %s)", name, ", ".join(self.profile.effects))
            return
        entry = self.profile.effects[key]
        params = {k: v for k, v in entry.items() if k != "effect"} | {"item": key}
        log.info("mutator %r -> %s (via bounce)", key, entry["effect"])
        self.emit(entry["effect"], params)

    # ---- item handling with replay protection ----
    def _state_path(self) -> Path:
        safe = re.sub(r"[^A-Za-z0-9_.-]", "_", f"{self.seed}_{self.slot}")
        return self.state_dir / f"{safe}.json"

    def _last_index(self, index: int, n: int) -> int:
        if self._last is None:
            p = self._state_path()
            if p.exists():
                self._last = json.loads(p.read_text())["index"]
            elif self.skip_backlog and index == 0:
                self._last = index + n   # first run mid-game: don't re-fire old traps
            else:
                self._last = 0
        return self._last

    def _flush(self):
        while self._pending:
            index, items = self._pending.pop(0)
            last = self._last_index(index, len(items))
            for i, it in enumerate(items, start=index):
                if i < last:
                    continue
                name = self.item_names.get(it["item"])
                entry = self.profile.effects.get(name)
                if entry:
                    params = {k: v for k, v in entry.items() if k != "effect"} | {"item": name}
                    log.info("item %r -> %s", name, entry["effect"])
                    self.emit(entry["effect"], params)
            self._last = max(self._last, index + len(items))
            self.state_dir.mkdir(parents=True, exist_ok=True)
            self._state_path().write_text(json.dumps({"index": self._last}))