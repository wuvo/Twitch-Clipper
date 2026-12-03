# Twitch clipper

Finds highlights in Wuvo's Twitch VODs, cuts 16:9 and 9:16 clips, builds a montage, and uploads everything. It runs entirely on GitHub Actions.

## Status

| Stage | What | State |
|---|---|---|
| 1 | Find new VODs, download chat + audio | built |
| 2 | Highlight detection (chat spikes, audio loudness) | built (kill feed comes last) |
| 3 | Cut 16:9 + 9:16 clips | next |
| 4 | Montage with music, beat-synced | |
| 5 | Upload to GitHub Releases, Discord summary | |

## How it avoids the runner limits

A runner has about 14 GB of disk and a 6-hour time limit. To stay under both, the full VOD is never downloaded:

1. The chat log comes down as JSON (TwitchDownloaderCLI).
2. The audio-only rendition is fetched in 60-minute chunks, which is about 70 MB per hour of stream.
3. Highlights are scored from chat and audio.
4. Only the chosen time ranges are downloaded at 1080p and cut.

Every download is retried with backoff. If Twitch blocks the runner's IP, the run fails with a message in the job summary saying so. The VOD stays unprocessed and is retried on the next run, up to 5 times.

## Secrets

Add these under **Settings → Secrets and variables → Actions → New repository secret**.

| Secret | Needed for | Where to get it |
|---|---|---|
| `TWITCH_CLIENT_ID` | Stage 1 | Go to https://dev.twitch.tv/console/apps and click **Register Your Application**. Use any name, set the OAuth Redirect URL to `http://localhost`, the category to *Application Integration*, and the client type to *Confidential*. Then click **Manage** and copy the **Client ID**. |
| `TWITCH_CLIENT_SECRET` | Stage 1 | Same page as the Client ID. Click **New Secret** and copy the value. It's shown only once. |
| `DISCORD_WEBHOOK_URL` | Stage 5 | In Discord, open the channel's settings (the gear icon), then **Integrations → Webhooks → New Webhook**. Name it, then click **Copy Webhook URL**. |
| `TWITCH_COOKIES` | optional | Only needed if your VODs are subscriber-only. Paste the contents of a Netscape-format `cookies.txt` for twitch.tv. |

GitHub Releases needs no secret, because it uses the token the workflow already has.

## Running it

- **Manual test:** Go to **Actions → Twitch clipper → Run workflow** and paste a VOD URL. Manual runs don't change `state/processed.json` unless `vods.mark_manual_runs_processed` is true. Tick *keep files* to download the chat and audio as an artifact.
- **Scheduled:** Every 4 hours. This is switched on once Stage 3 lands. Processed VOD IDs are saved in `state/processed.json` and committed back to the repo.

Everything tunable is in `config.yaml`: clip count and length, padding, score thresholds, signal weights, and montage settings.

## Music

Put tracks in `music/`. This repo is public, so only add released songs.

## Local run

```bash
pip install -r requirements.txt   # also needs ffmpeg and TwitchDownloaderCLI on PATH
export TWITCH_CLIENT_ID=... TWITCH_CLIENT_SECRET=...
python -m clipper.main --list                  # what would be processed
python -m clipper.main --vod-url https://www.twitch.tv/videos/123 --keep-files
```

## Prior art used for ideas

- scherroman/mugen: beat-synced cuts with librosa
- mipacd/auto-clip-tool: chat-spike scoring
- AntonioCheca/killfeedOW: Overwatch kill feed with OpenCV

## Tuning highlights

Each run writes `scores.csv` next to `highlights.json` in the work folder. Tick *keep files* on a manual run to download them. Each row is one 10-second window with its combined score and per-signal z-scores. Change `highlights.min_score`, the weights, and the padding in `config.yaml` based on what you see.

- **Chat**: weighted messages per window, compared to the whole stream with a median-based z-score. It's shifted back 6 seconds because chat reacts late. Messages containing hype words count extra.
- **Audio**: the loudest second in each window, compared to the surrounding 5 minutes. A loud game or a quiet menu doesn't skew the rest of the stream.
