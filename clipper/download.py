"""Downloads with retries. Never pulls a full-quality VOD: audio in chunks, chat as JSON,
and (later stages) only the video sections that become clips."""
from __future__ import annotations

import shutil
import subprocess
import time
from pathlib import Path

from .config import Config

BLOCK_HINTS = ("403", "forbidden", "geo", "blocked", "unable to download", "integrity", "429")


class DownloadError(RuntimeError):
    pass


def _tail(text: str, n: int = 15) -> str:
    return "\n".join((text or "").strip().splitlines()[-n:])


def run_with_retries(cmd: list[str], what: str, cfg: Config, check_file: Path | None = None) -> None:
    attempts = int(cfg.get_path("download.retries", 4))
    wait = int(cfg.get_path("download.retry_wait_seconds", 30))
    last = ""
    for attempt in range(1, attempts + 1):
        print(f"[download] {what}: attempt {attempt}/{attempts}", flush=True)
        proc = subprocess.run(cmd, capture_output=True, text=True)
        ok = proc.returncode == 0 and (check_file is None or (check_file.exists() and check_file.stat().st_size > 0))
        if ok:
            return
        last = _tail(proc.stderr or proc.stdout)
        print(f"[download] {what} failed (exit {proc.returncode}):\n{last}", flush=True)
        if attempt < attempts:
            time.sleep(wait)
            wait *= 2
    hint = ""
    if any(h in last.lower() for h in BLOCK_HINTS):
        hint = (
            "\nThis looks like Twitch refusing the GitHub runner's IP. It usually clears on a later run; "
            "the VOD stays unprocessed and will be retried next time."
        )
    raise DownloadError(f"{what} failed after {attempts} attempts.{hint}\nLast output:\n{last}")


def _ytdlp_base(cfg: Config) -> list[str]:
    cmd = ["yt-dlp", "--no-progress", "--no-playlist", "--retries", "10", "--fragment-retries", "10",
           "--concurrent-fragments", "4"]
    cookies = Path("cookies.txt")
    if cookies.exists():  # written from the optional TWITCH_COOKIES secret, for sub-only VODs
        cmd += ["--cookies", str(cookies)]
    return cmd


def download_chat(vod_id: str, out: Path, cfg: Config) -> Path:
    exe = shutil.which("TwitchDownloaderCLI")
    if not exe:
        raise DownloadError("TwitchDownloaderCLI is not installed.")
    out.parent.mkdir(parents=True, exist_ok=True)
    run_with_retries(
        [exe, "chatdownload", "--id", vod_id, "-o", str(out), "--collision", "Overwrite"],
        f"chat log for {vod_id}", cfg, check_file=out,
    )
    return out


def download_audio_chunks(vod_url: str, duration_s: int, out_dir: Path, cfg: Config) -> list[tuple[int, Path]]:
    """Fetch the VOD's audio-only rendition in chunks. Returns [(start_seconds, file)]."""
    out_dir.mkdir(parents=True, exist_ok=True)
    chunk = int(cfg.get_path("download.audio_chunk_minutes", 60)) * 60
    chunks = []
    for start in range(0, max(duration_s, 1), chunk):
        end = min(start + chunk, duration_s)
        out = out_dir / f"audio_{start:06d}.m4a"
        if not (out.exists() and out.stat().st_size > 0):
            run_with_retries(
                _ytdlp_base(cfg) + [
                    "-f", "Audio_Only/bestaudio/worst",
                    "--download-sections", f"*{start}-{end}",
                    "-o", str(out), vod_url,
                ],
                f"audio {start // 60}-{end // 60} min", cfg, check_file=out,
            )
        chunks.append((start, out))
    return chunks


def download_section(vod_url: str, start: float, end: float, out: Path, cfg: Config) -> Path:
    """Fetch only [start, end] of the VOD at up to 1080p (used when cutting clips)."""
    out.parent.mkdir(parents=True, exist_ok=True)
    run_with_retries(
        _ytdlp_base(cfg) + [
            "-f", cfg.get_path("download.clip_quality", "best[height<=1080]/best"),
            "--download-sections", f"*{start:.1f}-{end:.1f}",
            "--force-keyframes-at-cuts",
            "--remux-video", "mp4",
            "-o", str(out), vod_url,
        ],
        f"video {start:.0f}-{end:.0f}s", cfg, check_file=out,
    )
    return out
