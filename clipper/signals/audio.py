"""Audio loudness per window. Each chunk is decoded by ffmpeg to low-rate mono PCM and
reduced to one number per second, so memory stays small even for 10-hour VODs."""
from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np

RATE = 8000


def _chunk_rms_per_second(path: Path) -> np.ndarray:
    proc = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(RATE), "-f", "s16le", "-"],
        capture_output=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg could not decode {path.name}: {proc.stderr.decode()[-300:]}")
    pcm = np.frombuffer(proc.stdout, dtype=np.int16).astype(np.float32) / 32768.0
    secs = len(pcm) // RATE
    if secs == 0:
        return np.zeros(0)
    frames = pcm[: secs * RATE].reshape(secs, RATE)
    return np.sqrt(np.mean(frames ** 2, axis=1) + 1e-10)


def loudness(chunks: list[tuple[int, Path]], duration_s: int, window: int,
             delete_after: bool = True) -> np.ndarray:
    """Loudness in dB per window (the loudest second in each window)."""
    per_sec = np.full(duration_s + 1, np.nan, dtype=np.float32)
    for start, path in chunks:
        rms = _chunk_rms_per_second(path)
        end = min(start + len(rms), len(per_sec))
        per_sec[start:end] = rms[: end - start]
        if delete_after:
            path.unlink(missing_ok=True)
    db = 20 * np.log10(np.nan_to_num(per_sec, nan=1e-5) + 1e-5)
    n = duration_s // window + 1
    padded = np.full(n * window, db.min(), dtype=np.float32)
    padded[: min(len(db), len(padded))] = db[: len(padded)]
    return padded.reshape(n, window).max(axis=1)
