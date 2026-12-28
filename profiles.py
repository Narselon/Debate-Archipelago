from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from remap import PadRemap


@dataclass
class Profile:
    game: str
    process: str
    effects: dict          # item name -> {effect: ..., duration: ..., ...}
    limits: dict
    input: str = "gamepad"             # gamepad | keyboard | both | none
    pad_index: int = 0
    max_speed: int = 1600              # highest BizHawk speed (percent) speed effects may reach
    stream_visible: bool = False       # overlays visible to NDI/OBS (effects read the emulator window directly)
    base_speed: int = 100              # BizHawk speed (percent) that speed effects return to
    reverse_pad: PadRemap | None = None
    reverse_keys: dict = field(default_factory=dict)


def load_profile(game: str, directory: str) -> Profile:
    for p in sorted(Path(directory).glob("*.yaml")):
        data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        if data.get("game") != game:
            continue
        rev = data.get("reverse_controls") or {}
        pad = PadRemap(rev.get("buttons"), rev.get("axes")) if (rev.get("buttons") or rev.get("axes")) else None
        return Profile(
            game=game,
            process=(data.get("window_match") or {}).get("process", ""),
            effects=data.get("effects") or {},
            limits=data.get("limits") or {},
            input=data.get("input", "gamepad"),
            pad_index=int(data.get("pad_index", 0)),
            base_speed=int(data.get("base_speed", 100)),
            stream_visible=bool(data.get("stream_visible", False)),
            max_speed=int(data.get("max_speed", 1600)),
            reverse_pad=pad,
            reverse_keys=rev.get("keys") or {},
        )
    raise SystemExit(f"No profile for game {game!r} in {directory!r}")


def _norm(name) -> str:
    s = str(name).strip().lower()
    return s[len("mutator:"):].strip() if s.startswith("mutator:") else s


def find_entry(name, keys):
    """Match what someone typed to a profile entry. Case and the 'Mutator:' prefix don't matter; an exact match
    wins, otherwise a unique prefix, otherwise a unique substring ('invert' -> 'Mutator: Invert Colors').
    Returns (key or None, candidates): several candidates and no key means the name was ambiguous."""
    n = _norm(name)
    if not n:
        return None, []
    norm = {k: _norm(k) for k in keys}
    exact = [k for k, v in norm.items() if v == n]
    if exact:
        return exact[0], exact
    for test in (lambda v: v.startswith(n), lambda v: n in v):
        hits = [k for k, v in norm.items() if test(v)]
        if len(hits) == 1:
            return hits[0], hits
        if hits:
            return None, hits
    return None, []