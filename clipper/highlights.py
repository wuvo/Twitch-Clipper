"""Stage 2: turn chat + audio (+ optional kill feed) into a ranked list of moments."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from . import scoring
from .signals import audio as audio_sig
from .signals import chat as chat_sig


def detect(vod, chat_path: Path | None, audio_chunks, cfg, out_dir: Path, keep_audio: bool = False) -> list[scoring.Moment]:
    h = cfg.get("highlights", {})
    window = int(h.get("window_seconds", 10))
    weights = dict(h.get("weights", {"chat": 1.0, "audio": 1.0}))

    raw: dict[str, np.ndarray | None] = {"chat": None, "audio": None}
    zs: dict[str, np.ndarray | None] = {"chat": None, "audio": None}

    if chat_path and chat_path.exists():
        raw["chat"] = chat_sig.activity(
            chat_path, vod.duration_s, window,
            float(h.get("chat_delay_seconds", 6)),
            list(h.get("chat_hype_words", [])), float(h.get("chat_hype_word_bonus", 0.5)),
        )
        if raw["chat"].sum() >= 20:           # too few messages to mean anything
            zs["chat"] = scoring.robust_z(raw["chat"])

    if audio_chunks:
        raw["audio"] = audio_sig.loudness(audio_chunks, vod.duration_s, window, delete_after=not keep_audio)
        baseline = int(float(h.get("audio_baseline_minutes", 5)) * 60 / window)
        zs["audio"] = scoring.local_z(raw["audio"], baseline)

    score = scoring.combine(zs, weights)
    moments = scoring.pick_moments(score, zs, window, vod.duration_s, h)

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "highlights.json").write_text(json.dumps({
        "vod": vod.__dict__,
        "signals_used": [k for k, v in zs.items() if v is not None],
        "moments": [m.to_dict() for m in moments],
    }, indent=2), encoding="utf-8")
    # Per-window scores, handy for tuning thresholds in config.yaml.
    with open(out_dir / "scores.csv", "w", encoding="utf-8") as f:
        f.write("time_s,score," + ",".join(k for k in zs if zs[k] is not None) + "\n")
        for i in range(len(score)):
            vals = [f"{zs[k][i]:.2f}" for k in zs if zs[k] is not None and i < len(zs[k])]
            f.write(f"{i * window},{score[i]:.2f}," + ",".join(vals) + "\n")
    return moments


def fmt_time(s: float) -> str:
    s = int(s)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}"
