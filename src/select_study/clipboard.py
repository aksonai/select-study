"""Wayland clipboard watcher.

``wl-paste --watch`` needs the wlroots data-control protocol, which GNOME's
compositor does not implement, so we poll ``wl-paste -n`` on an interval
instead. A background thread compares successive reads and pushes new
clipboard contents onto a queue. The clipboard content present at startup is
treated as baseline and never reported.
"""

from __future__ import annotations

import queue
import shutil
import subprocess
import threading


class ClipboardError(RuntimeError):
    pass


def _read_clipboard() -> str:
    result = subprocess.run(
        ["wl-paste", "-n", "-t", "text"],
        capture_output=True,
        timeout=5,
    )
    if result.returncode != 0:  # empty clipboard or non-text content
        return ""
    return result.stdout.decode("utf-8", errors="replace")


class ClipboardWatcher:
    # transient wl-paste hiccups happen (e.g. the clipboard owner is busy or
    # exits mid-transfer); only give up when they persist
    MAX_CONSECUTIVE_FAILURES = 5

    def __init__(self, interval: float = 0.7) -> None:
        if shutil.which("wl-paste") is None:
            raise ClipboardError(
                "wl-paste not found. Install it with:  sudo apt install wl-clipboard"
            )
        self.interval = interval
        self.entries: queue.Queue[str] = queue.Queue()
        self.error: str | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._failed = False

    def start(self) -> None:
        self._thread = threading.Thread(target=self._poll_loop, daemon=True)
        self._thread.start()

    def get(self, timeout: float | None = None) -> str | None:
        """Return the next clipboard entry, or None on timeout."""
        try:
            return self.entries.get(timeout=timeout)
        except queue.Empty:
            return None

    def stop(self) -> None:
        self._stop.set()

    def alive(self) -> bool:
        return not self._failed and self._thread is not None and self._thread.is_alive()

    def _poll_loop(self) -> None:
        last = self._safe_read() or ""  # baseline: ignore what's already copied
        failures = 0
        while not self._stop.wait(self.interval):
            current = self._safe_read()
            if current is None:
                failures += 1
                if failures >= self.MAX_CONSECUTIVE_FAILURES:
                    self._failed = True
                    return
                continue
            failures = 0
            if current != last:
                last = current
                if current.strip():
                    self.entries.put(current)

    def _safe_read(self) -> str | None:
        """Read the clipboard; on failure record the error and return None."""
        try:
            return _read_clipboard()
        except Exception as exc:
            self.error = f"{type(exc).__name__}: {exc}"
            return None
