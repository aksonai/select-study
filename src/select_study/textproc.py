"""Cleanup of text copied from PDF/EPUB readers, plus junk filters."""

from __future__ import annotations

import re

LIGATURES = {
    "ﬀ": "ff",
    "ﬁ": "fi",
    "ﬂ": "fl",
    "ﬃ": "ffi",
    "ﬄ": "ffl",
    "­": "",  # soft hyphen
    "’": "'",
    "‘": "'",
    "“": '"',
    "”": '"',
}

_URL_RE = re.compile(r"^(https?://|www\.|file://|/)\S+$")


def clean(text: str) -> str:
    """Normalize a clipboard snippet copied from a PDF/EPUB.

    PDF viewers copy hard line breaks and hyphenated words exactly as laid
    out on the page; rejoin them so the model sees flowing prose.
    """
    for src, dst in LIGATURES.items():
        text = text.replace(src, dst)
    # rejoin words hyphenated across a line break: "exam-\nple" -> "example"
    text = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", text)
    # blank lines are real paragraph breaks; single newlines are layout
    text = re.sub(r"\n\s*\n", "\0", text)
    text = re.sub(r"\s*\n\s*", " ", text)
    text = text.replace("\0", "\n\n")
    text = re.sub(r"[ \t]+", " ", text)
    return text.strip()


class SnippetFilter:
    """Decides whether a cleaned clipboard snippet is worth explaining."""

    def __init__(self, min_length: int = 20) -> None:
        self.min_length = min_length
        self._last_snippet: str | None = None
        self._last_output: str = ""

    def note_output(self, text: str) -> None:
        """Record the explanation we printed, so copies of it are ignored."""
        self._last_output = text

    def reason_to_skip(self, snippet: str) -> str | None:
        """Return a human-readable skip reason, or None if it should be explained."""
        if snippet == self._last_snippet:
            return "same as previous copy"
        if len(snippet) < self.min_length:
            return f"shorter than {self.min_length} characters"
        if _URL_RE.match(snippet):
            return "looks like a URL or file path"
        if self._last_output and snippet in self._last_output:
            return "copied from my own output"
        return None

    def accept(self, snippet: str) -> None:
        self._last_snippet = snippet
