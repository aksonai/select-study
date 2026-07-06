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
    def __init__(self, interval: float = 0.7) -> None:
        if shutil.which("wl-paste") is None:
            raise ClipboardError(
                "wl-paste not found. Install it with:  sudo apt install wl-clipboard"
            )
        self.interval = interval
        self.entries: queue.Queue[str] = queue.Queue()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._failed = False
        self.error: str | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._poll_loop, daemon=True)
        self._thread.start()

    def _poll_loop(self) -> None:
        max_consecutive_failures = 5
        failures = 0
        try:
            last = _read_clipboard()  # baseline: ignore whatever is already copied
        except Exception:
            last = ""
        while not self._stop.wait(self.interval):
            try:
                current = _read_clipboard()
                failures = 0
            except Exception as exc:
                # transient wl-paste hiccups happen (e.g. the clipboard owner
                # is busy or exits mid-transfer); only give up if persistent
                failures += 1
                if failures >= max_consecutive_failures:
                    self.error = f"{type(exc).__name__}: {exc}"
                    self._failed = True
                    return
                continue
            if current != last:
                last = current
                if current.strip():
                    self.entries.put(current)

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
