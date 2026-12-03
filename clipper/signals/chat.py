"""Chat activity per window, from a TwitchDownloaderCLI chat JSON."""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np


def activity(chat_json: Path, duration_s: int, window: int, delay: float,
             hype_words: list[str], hype_bonus: float) -> np.ndarray:
    """Weighted message count per window. Shifted back by `delay` because chat reacts late."""
    data = json.loads(chat_json.read_text(encoding="utf-8"))
    n = duration_s // window + 1
    counts = np.zeros(n, dtype=float)
    pattern = None
    if hype_words:
        pattern = re.compile(r"\b(" + "|".join(re.escape(w.lower()) for w in hype_words) + r")\b")
    for c in data.get("comments", []):
        t = float(c.get("content_offset_seconds", 0)) - delay
        if t < 0:
            t = 0
        idx = int(t // window)
        if idx >= n:
            continue
        body = (c.get("message") or {}).get("body", "") or ""
        weight = 1.0
        if pattern and pattern.search(body.lower()):
            weight += hype_bonus
        counts[idx] += weight
    return counts
