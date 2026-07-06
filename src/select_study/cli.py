"""select-study — watch the clipboard, explain what you copy with an LLM."""

from __future__ import annotations

import argparse
import select
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

from rich.console import Console
from rich.live import Live
from rich.markdown import Markdown
from rich.panel import Panel

from . import __version__, llm, notes, prompts, textproc
from .clipboard import ClipboardError, ClipboardWatcher

console = Console()

INTERRUPTED_MARK = "\n\n*(interrupted)*"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="select-study",
        description="Copy text in any PDF/EPUB reader; get an explanation here.",
    )
    parser.add_argument(
        "--provider", choices=sorted(llm.DEFAULT_MODELS), default=None,
        help="LLM backend (default: ollama; auto-set to gemini for gemini-* models)",
    )
    parser.add_argument(
        "--model", default=None,
        help="model name (defaults: ollama → gemma4:latest, gemini → gemini-2.5-flash)",
    )
    parser.add_argument("--topic", default=None, help="subject you are studying, for context")
    parser.add_argument(
        "--mode", choices=sorted(prompts.MODES), default="explain",
        help="explanation style",
    )
    parser.add_argument(
        "--min-length", type=int, default=20,
        help="ignore copied snippets shorter than this",
    )
    parser.add_argument("--no-notes", action="store_true", help="do not save notes")
    parser.add_argument(
        "--notes-dir", type=Path, default=Path("notes"),
        help="directory for per-day markdown notes",
    )
    parser.add_argument("--version", action="version", version=f"select-study {__version__}")
    return parser.parse_args(argv)


def truncate(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit] + "…"


def print_error(message: str) -> None:
    console.print(f"[red]error:[/red] {message}")


def stream_markdown(chunks: Iterator[str], buf: list[str], status: str) -> str:
    """Render streamed chunks as live-updating markdown; return the full text.

    Chunks are also collected into `buf` so the caller can recover the
    partial text if the stream is interrupted (Ctrl+C mid-generation).
    """
    buf.clear()
    chunks = iter(chunks)
    # slow models can take a long time before the first token; show a
    # spinner so the tool doesn't look stuck
    with console.status(f"[dim]{status}[/dim]"):
        try:
            buf.append(next(chunks))
        except StopIteration:
            return ""
    with Live(console=console, refresh_per_second=8, vertical_overflow="visible") as live:
        live.update(Markdown("".join(buf)))
        for piece in chunks:
            buf.append(piece)
            live.update(Markdown("".join(buf)))
    return "".join(buf)


@dataclass
class Exchange:
    """One explained passage plus its follow-up Q&As, awaiting a note flush."""

    passage: str
    explanation: str = ""
    followups: list[tuple[str, str]] = field(default_factory=list)


class App:
    """Wires the clipboard watcher, LLM backend, UI, and notes together."""

    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.backend = llm.make_backend(args.provider)
        self.backend.check(args.model)
        self.watcher = ClipboardWatcher()
        self.notebook = None if args.no_notes else notes.NoteBook(args.notes_dir)
        self.snippets = textproc.SnippetFilter(min_length=args.min_length)
        self._pending_copy: str | None = None  # arrived while we were busy

    def run(self) -> int:
        self.watcher.start()
        self._print_banner()
        try:
            while True:
                raw = self._next_copy()
                if raw is None:
                    print_error(
                        f"clipboard watcher exited ({self.watcher.error or 'unknown cause'})"
                    )
                    return 1
                self._handle_copy(raw)
        except KeyboardInterrupt:
            console.print()
        finally:
            self.watcher.stop()
        console.print("[bold]👋 happy studying[/bold]")
        return 0

    def _print_banner(self) -> None:
        topic = f", topic: {self.args.topic}" if self.args.topic else ""
        console.print(
            f"[bold]📋 select-study[/bold] — watching clipboard "
            f"(model: [cyan]{self.args.provider}/{self.args.model}[/cyan], "
            f"mode: {self.args.mode}{topic}). Copy text to begin, Ctrl+C to quit."
        )

    def _next_copy(self) -> str | None:
        """Block until a clipboard entry arrives; None if the watcher died."""
        if self._pending_copy is not None:
            raw, self._pending_copy = self._pending_copy, None
            return raw
        while True:
            raw = self.watcher.get(timeout=0.5)
            if raw is not None:
                return raw
            if not self.watcher.alive():
                return None

    def _handle_copy(self, raw: str) -> None:
        passage = textproc.clean(raw)
        skip = self.snippets.reason_to_skip(passage)
        if skip:
            console.print(f"[dim]— skipped copy ({skip})[/dim]")
            return
        self.snippets.accept(passage)
        console.print()
        console.print(Panel(truncate(passage, 600), title="Copied", style="dim", expand=False))
        self._study(passage)

    def _study(self, passage: str) -> None:
        """Explain a passage, take follow-up questions, and record it all."""
        conversation = llm.Conversation(
            self.backend, self.args.model, self.args.mode, self.args.topic
        )
        exchange = Exchange(passage)
        try:
            explanation = self._stream_answer(
                conversation.explain(passage),
                status=f"Thinking about '{truncate(passage, 80)}'…",
                save_partial=lambda text: setattr(exchange, "explanation", text),
            )
            if explanation is None:
                return
            exchange.explanation = explanation
            self.snippets.note_output(explanation)
            self._followup_loop(conversation, exchange)
        finally:
            self._flush(exchange)

    def _followup_loop(self, conversation: llm.Conversation, exchange: Exchange) -> None:
        while True:
            kind, payload = self._wait_followup_or_copy()
            if kind == "copy":
                self._pending_copy = payload
                return
            if kind == "done":
                return
            answer = self._stream_answer(
                conversation.ask(payload),
                status=f"Thinking about '{payload}'…",
                save_partial=lambda text: exchange.followups.append((payload, text)),
            )
            if answer is not None:
                self.snippets.note_output(answer)
                exchange.followups.append((payload, answer))

    def _stream_answer(
        self,
        chunks: Iterator[str],
        status: str,
        save_partial: Callable[[str], None],
    ) -> str | None:
        """Stream one model answer to the screen.

        Returns the full text, or None on a (reported) LLM error. On Ctrl+C
        the partial text is handed to `save_partial` so it still reaches the
        notes, then the interrupt propagates.
        """
        buf: list[str] = []
        try:
            return stream_markdown(chunks, buf, status)
        except llm.LLMError as exc:
            print_error(str(exc))
            return None
        except KeyboardInterrupt:
            if buf:
                save_partial("".join(buf) + INTERRUPTED_MARK)
            raise

    def _wait_followup_or_copy(self) -> tuple[str, str]:
        """Wait for whichever comes first: a typed line or a clipboard entry.

        Returns ("followup", question) | ("copy", text) | ("done", "").
        """
        if not sys.stdin.isatty():
            entry = self.watcher.get(timeout=None)
            return ("copy", entry) if entry is not None else ("done", "")
        console.print(
            "[dim]❓ Follow-up question (or press Enter / copy new text to continue):[/dim] ",
            end="",
        )
        while True:
            entry = self.watcher.get(timeout=0.0)
            if entry is not None:
                console.print()
                return ("copy", entry)
            if select.select([sys.stdin], [], [], 0.2)[0]:
                line = sys.stdin.readline().strip()
                return ("followup", line) if line else ("done", "")

    def _flush(self, exchange: Exchange) -> None:
        if not exchange.explanation or self.notebook is None:
            return
        path = self.notebook.record(
            exchange.passage, exchange.explanation, exchange.followups
        )
        console.print(f"[dim]💾 saved to {path}[/dim]")


def run(args: argparse.Namespace) -> int:
    args.provider, args.model = llm.resolve(args.provider, args.model)
    try:
        app = App(args)
    except (llm.LLMError, ClipboardError) as exc:
        print_error(str(exc))
        return 1
    return app.run()


def main() -> None:
    sys.exit(run(parse_args()))


if __name__ == "__main__":
    main()
