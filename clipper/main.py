"""Entry point.

  python -m clipper.main                       # scheduled: process new VODs from the channel
  python -m clipper.main --vod-url URL         # manual: process one VOD (testing)
  python -m clipper.main --list                # just show what would be processed
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

from . import config as config_mod
from . import state as state_mod
from .download import DownloadError, download_audio_chunks, download_chat
from .highlights import detect, fmt_time
from .report import Report
from .twitch import Twitch, Vod, vod_id_from_url

MAX_FAILED_ATTEMPTS = 5


def pending_vods(tw: Twitch, cfg, state: dict) -> list[Vod]:
    min_len = int(cfg.get_path("vods.min_duration_minutes", 10)) * 60
    out = []
    for v in tw.archives(cfg["channel"], int(cfg.get_path("vods.lookback", 20))):
        entry = state.get(v.id, {})
        if state_mod.is_done(state, v.id) or v.duration_s < min_len:
            continue
        if entry.get("status") == "failed" and entry.get("attempts", 0) >= MAX_FAILED_ATTEMPTS:
            continue
        out.append(v)
    out.reverse()  # oldest first
    return out[: int(cfg.get_path("vods.max_per_run", 2))]


def process_vod(vod: Vod, cfg, work: Path, report: Report, keep_files: bool = False) -> dict:
    """Runs every stage that exists so far. Returns a result dict for state/report."""
    vdir = work / vod.id
    vdir.mkdir(parents=True, exist_ok=True)
    (vdir / "vod.json").write_text(json.dumps(vod.__dict__, indent=2), encoding="utf-8")
    report.add(f"## {vod.title}")
    report.add(f"- VOD: {vod.url} ({vod.duration_s // 3600}h{vod.duration_s % 3600 // 60:02d}m)")

    # Stage 1: chat + audio. Chat failure is not fatal: audio alone can still find highlights.
    result: dict = {"title": vod.title, "url": vod.url}
    chat_path: Path | None = vdir / "chat.json"
    try:
        download_chat(vod.id, vdir / "chat.json", cfg)
        n = len(json.loads((vdir / "chat.json").read_text(encoding="utf-8")).get("comments", []))
        report.add(f"- Chat: {n} messages")
        result["chat_messages"] = n
    except DownloadError as e:
        report.add(f"- ⚠️ Chat download failed, continuing with audio only: {str(e).splitlines()[0]}")
        result["chat_messages"] = None
        chat_path = None

    chunks = download_audio_chunks(vod.url, vod.duration_s, vdir / "audio", cfg)
    size_mb = sum(p.stat().st_size for _, p in chunks) / 1e6
    report.add(f"- Audio: {len(chunks)} chunk(s), {size_mb:.0f} MB")
    result["audio_chunks"] = len(chunks)

    # Stage 2: highlight detection. Audio chunks are deleted as they're analysed.
    moments = detect(vod, chat_path, chunks, cfg, vdir, keep_audio=keep_files)
    report.add(f"- Highlights: {len(moments)}")
    if moments:
        report.add("")
        report.add("| # | Time | Length | Score | Signals |")
        report.add("|---|---|---|---|---|")
        for i, m in enumerate(moments, 1):
            sig = ", ".join(f"{k} {v:+.1f}" for k, v in m.signals.items())
            report.add(f"| {i} | [{fmt_time(m.start)}]({vod.url}?t={int(m.start)}s) | {m.end - m.start:.0f}s | {m.score:.1f} | {sig} |")
        report.add("")
    result["highlights"] = len(moments)

    # Stage 3+ plug in here (cutting, montage, upload).
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--vod-url", help="Process just this VOD (manual test run)")
    ap.add_argument("--list", action="store_true", help="List VODs that would be processed and exit")
    ap.add_argument("--work-dir", default="work")
    ap.add_argument("--keep-files", action="store_true", help="Don't delete downloads afterwards")
    args = ap.parse_args(argv)

    cfg = config_mod.load()
    state = state_mod.load()
    tw = Twitch()
    report = Report()
    work = Path(args.work_dir)

    manual = bool(args.vod_url)
    vods = [tw.vod(vod_id_from_url(args.vod_url))] if manual else pending_vods(tw, cfg, state)
    if not vods:
        report.add(f"No new VODs for **{cfg['channel']}**.")
        report.write()
        return 0
    report.add(f"Channel **{cfg['channel']}**: {len(vods)} VOD(s) to process" + (" (manual run)" if manual else ""))
    if args.list:
        for v in vods:
            report.add(f"- {v.label} {v.url}")
        report.write()
        return 0

    save_state = not manual or cfg.get_path("vods.mark_manual_runs_processed", False)
    for vod in vods:
        try:
            result = process_vod(vod, cfg, work, report, keep_files=args.keep_files)
            if save_state:
                # "done" is only set once the full pipeline exists (Stage 5); until then the
                # VOD is recorded as downloaded so later stages can be tested on it.
                state_mod.mark(state, vod.id, "downloaded", **result)
        except DownloadError as e:
            report.fail(f"Download failed: {vod.label}", str(e))
            if save_state:
                state_mod.mark(state, vod.id, "failed", title=vod.title, error=str(e).splitlines()[0])
        finally:
            if not args.keep_files:
                shutil.rmtree(work / vod.id / "audio", ignore_errors=True)

    report.write()
    return 1 if report.failed else 0


if __name__ == "__main__":
    sys.exit(main())
