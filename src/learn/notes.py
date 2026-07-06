"""Append study exchanges to a per-day markdown notes file."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path


class NoteBook:
    def __init__(self, notes_dir: Path) -> None:
        self.notes_dir = notes_dir

    def today_file(self) -> Path:
        return self.notes_dir / f"{datetime.now():%Y-%m-%d}.md"

    def record(
        self,
        passage: str,
        explanation: str,
        followups: list[tuple[str, str]],
    ) -> Path:
        """Append one exchange; returns the file written."""
        self.notes_dir.mkdir(parents=True, exist_ok=True)
        path = self.today_file()
        is_new = not path.exists()
        quoted = "\n".join(f"> {line}" for line in passage.splitlines())
        parts = []
        if is_new:
            parts.append(f"# Study notes — {datetime.now():%Y-%m-%d}\n")
        parts.append(f"\n## {datetime.now():%H:%M}\n")
        parts.append(f"\n{quoted}\n")
        parts.append(f"\n{explanation.strip()}\n")
        for question, answer in followups:
            parts.append(f"\n**Q: {question.strip()}**\n")
            parts.append(f"\n{answer.strip()}\n")
        with path.open("a", encoding="utf-8") as fh:
            fh.write("".join(parts))
        return path
