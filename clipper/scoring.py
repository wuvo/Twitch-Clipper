"""Combine signals into a score per window, then turn peaks into padded, merged clips."""
from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np


@dataclass
class Moment:
    start: float
    end: float
    peak: float          # time of the best window
    score: float
    signals: dict

    def to_dict(self) -> dict:
        return asdict(self)


def robust_z(x: np.ndarray) -> np.ndarray:
    """Z-score using median/MAD so a few huge spikes don't hide the rest."""
    med = np.median(x)
    mad = np.median(np.abs(x - med)) * 1.4826
    if mad < 1e-6:
        mad = np.std(x) or 1.0
    return (x - med) / mad


def local_z(x: np.ndarray, baseline_windows: int) -> np.ndarray:
    """How much each window stands out from its neighbourhood (rolling median)."""
    if baseline_windows < 3 or len(x) < baseline_windows:
        return robust_z(x)
    half = baseline_windows // 2
    padded = np.pad(x, half, mode="edge")
    windows = np.lib.stride_tricks.sliding_window_view(padded, baseline_windows)[: len(x)]
    baseline = np.median(windows, axis=1)
    return robust_z(x - baseline)


def combine(signals: dict[str, np.ndarray], weights: dict[str, float]) -> np.ndarray:
    used = {k: v for k, v in signals.items() if v is not None and weights.get(k, 0) > 0}
    if not used:
        raise ValueError("No highlight signals available (chat and audio both missing?)")
    n = min(len(v) for v in used.values())
    total_w = sum(weights[k] for k in used)
    score = np.zeros(n)
    for k, v in used.items():
        score += weights[k] * np.clip(v[:n], -1, 8)   # quiet stretches don't cancel a spike; one signal can't drown the others
    return score / total_w


def pick_moments(score: np.ndarray, zs: dict[str, np.ndarray], window: int, duration_s: int, h: dict) -> list[Moment]:
    min_score = float(h.get("min_score", 2.0))
    gap = float(h.get("merge_gap_seconds", 15))
    pad_b, pad_a = float(h.get("pad_before_seconds", 8)), float(h.get("pad_after_seconds", 4))
    min_len, max_len = float(h.get("min_clip_seconds", 15)), float(h.get("max_clip_seconds", 60))
    max_clips = int(h.get("max_clips", 10))

    hot = np.where(score >= min_score)[0]
    groups: list[list[int]] = []
    for i in hot:
        if groups and (i - groups[-1][-1]) * window <= gap:
            groups[-1].append(int(i))
        else:
            groups.append([int(i)])

    moments = []
    for g in groups:
        best = max(g, key=lambda i: score[i])
        start = g[0] * window - pad_b
        end = (g[-1] + 1) * window + pad_a
        peak = best * window + window / 2
        if end - start > max_len:                 # long hype stretch: keep the part around the peak
            start = peak - max_len * 0.6
            end = start + max_len
        if end - start < min_len:
            extra = min_len - (end - start)
            start -= extra * 0.6
            end += extra * 0.4
        start, end = max(0.0, start), min(float(duration_s), end)
        moments.append(Moment(
            start=round(start, 1), end=round(end, 1), peak=round(peak, 1),
            score=round(float(score[best]), 2),
            signals={k: round(float(v[best]), 2) for k, v in zs.items() if v is not None and best < len(v)},
        ))

    # Merge moments that overlap after padding.
    moments.sort(key=lambda m: m.start)
    merged: list[Moment] = []
    for m in moments:
        if merged and m.start <= merged[-1].end and (max(m.end, merged[-1].end) - merged[-1].start) <= max_len:
            prev = merged[-1]
            prev.end = max(prev.end, m.end)
            if m.score > prev.score:
                prev.score, prev.peak, prev.signals = m.score, m.peak, m.signals
        else:
            if merged and m.start < merged[-1].end:   # overlapping but too long to merge: don't repeat footage
                m.start = merged[-1].end
            if m.end - m.start >= min_len / 2:
                merged.append(m)

    top = sorted(merged, key=lambda m: m.score, reverse=True)[:max_clips]
    return sorted(top, key=lambda m: m.start)
