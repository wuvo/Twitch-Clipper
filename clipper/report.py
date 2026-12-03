"""Writes the run summary to the GitHub Actions job summary (and stdout)."""
from __future__ import annotations

import os


class Report:
    def __init__(self) -> None:
        self.lines: list[str] = ["# Twitch clipper run", ""]
        self.failed = False

    def add(self, text: str = "") -> None:
        print(text, flush=True)
        self.lines.append(text)

    def fail(self, title: str, detail: str) -> None:
        self.failed = True
        self.add(f"## ❌ {title}")
        self.add("```")
        self.add(detail.strip())
        self.add("```")

    def write(self) -> None:
        path = os.environ.get("GITHUB_STEP_SUMMARY")
        if path:
            with open(path, "a", encoding="utf-8") as f:
                f.write("\n".join(self.lines) + "\n")
