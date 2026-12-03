"""Twitch Helix API: find the channel's archived VODs."""
from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass

import requests

HELIX = "https://api.twitch.tv/helix"
TOKEN_URL = "https://id.twitch.tv/oauth2/token"


@dataclass
class Vod:
    id: str
    title: str
    url: str
    duration_s: int
    created_at: str
    stream_id: str | None = None

    @property
    def label(self) -> str:
        return f"{self.title} ({self.id})"


def parse_duration(text: str) -> int:
    """'3h2m1s' -> 10921"""
    total = 0
    for value, unit in re.findall(r"(\d+)([hms])", text or ""):
        total += int(value) * {"h": 3600, "m": 60, "s": 1}[unit]
    return total


def vod_id_from_url(url: str) -> str:
    m = re.search(r"twitch\.tv/(?:\w+/)?videos?/(\d+)", url) or re.fullmatch(r"v?(\d+)", url.strip())
    if not m:
        raise SystemExit(f"Not a Twitch VOD URL: {url}")
    return m.group(1)


class Twitch:
    def __init__(self, client_id: str | None = None, client_secret: str | None = None):
        self.client_id = client_id or os.environ.get("TWITCH_CLIENT_ID", "")
        self.client_secret = client_secret or os.environ.get("TWITCH_CLIENT_SECRET", "")
        if not self.client_id or not self.client_secret:
            raise SystemExit(
                "TWITCH_CLIENT_ID and TWITCH_CLIENT_SECRET must be set (GitHub Actions secrets)."
            )
        self._token: str | None = None

    def _auth(self) -> str:
        if self._token:
            return self._token
        r = requests.post(
            TOKEN_URL,
            data={
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "grant_type": "client_credentials",
            },
            timeout=30,
        )
        if r.status_code != 200:
            raise SystemExit(f"Twitch auth failed ({r.status_code}). Check the client ID/secret.")
        self._token = r.json()["access_token"]
        return self._token

    def _get(self, path: str, **params) -> dict:
        for attempt in range(4):
            r = requests.get(
                f"{HELIX}/{path}",
                params=params,
                headers={"Client-Id": self.client_id, "Authorization": f"Bearer {self._auth()}"},
                timeout=30,
            )
            if r.status_code == 429 or r.status_code >= 500:
                time.sleep(5 * (attempt + 1))
                continue
            r.raise_for_status()
            return r.json()
        r.raise_for_status()
        return {}

    def user_id(self, login: str) -> str:
        data = self._get("users", login=login)["data"]
        if not data:
            raise SystemExit(f"Twitch channel '{login}' not found.")
        return data[0]["id"]

    def live_stream_id(self, user_id: str) -> str | None:
        data = self._get("streams", user_id=user_id)["data"]
        return data[0]["id"] if data else None

    def _to_vod(self, v: dict) -> Vod:
        return Vod(
            id=v["id"],
            title=v["title"],
            url=v["url"],
            duration_s=parse_duration(v["duration"]),
            created_at=v["created_at"],
            stream_id=v.get("stream_id"),
        )

    def archives(self, login: str, limit: int = 20) -> list[Vod]:
        """Past broadcasts, newest first. Skips the VOD of a stream that is still live."""
        uid = self.user_id(login)
        live = self.live_stream_id(uid)
        data = self._get("videos", user_id=uid, type="archive", first=min(limit, 100))["data"]
        return [self._to_vod(v) for v in data if not (live and v.get("stream_id") == live)]

    def vod(self, vod_id: str) -> Vod:
        data = self._get("videos", id=vod_id)["data"]
        if not data:
            raise SystemExit(f"VOD {vod_id} not found (deleted, or sub-only?).")
        return self._to_vod(data[0])
