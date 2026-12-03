"""Tracks which VODs are done, in state/processed.json (committed back by the workflow)."""
from __future__ import annotations

import json
from datetime import datetime, timezone

from .config import ROOT

STATE_FILE = ROOT / "state" / "processed.json"


def load() -> dict:
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text(encoding="utf-8") or "{}")
    return {}


def is_done(state: dict, vod_id: str) -> bool:
    return state.get(vod_id, {}).get("status") == "done"


def mark(state: dict, vod_id: str, status: str, **extra) -> None:
    entry = state.setdefault(vod_id, {})
    entry.update(extra)
    entry["status"] = status
    entry["updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    entry["attempts"] = entry.get("attempts", 0) + (1 if status == "failed" else 0)
    STATE_FILE.parent.mkdir(exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")
