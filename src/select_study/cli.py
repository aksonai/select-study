"""select-study — watch the clipboard, explain what you copy via a local Ollama model."""

from __future__ import annotations

import argparse
import select
import sys
from pathlib import Path

from rich.console import Console
from rich.markdown import Markdown
from rich.live import Live
from rich.panel import Panel

from . import __version__, llm, notes, prompts, textproc
from .clipboard import ClipboardError, ClipboardWatcher

console = Console()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="select-study",
        description="Copy text in any PDF/EPUB reader; get an explanation here.",
    )
    parser.add_argument(
        "--provider", choices=["ollama", "gemini"], default=None,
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


def stream_markdown(chunks, buf: list[str], status: str = "Thinking…") -> str:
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


def wait_followup_or_copy(watcher: ClipboardWatcher) -> tuple[str, str]:
    """Wait for whichever comes first: a typed line or a clipboard entry.

    Returns ("followup", question) | ("copy", text) | ("done", "").
    """
    if not sys.stdin.isatty():
        entry = watcher.get(timeout=None)
        return ("copy", entry) if entry is not None else ("done", "")
    console.print(
        "[dim]❓ Follow-up question (or press Enter / copy new text to continue):[/dim] ",
        end="",
    )
    while True:
        entry = watcher.get(timeout=0.0)
        if entry is not None:
            console.print()
            return ("copy", entry)
        readable, _, _ = select.select([sys.stdin], [], [], 0.2)
        if readable:
            line = sys.stdin.readline()
            if not line:  # stdin closed
                return ("done", "")
            line = line.strip()
            return ("followup", line) if line else ("done", "")


def run(args: argparse.Namespace) -> int:
    if args.provider is None:
        args.provider = "gemini" if (args.model or "").startswith("gemini") else "ollama"
    if args.model is None:
        args.model = llm.DEFAULT_MODELS[args.provider]
    try:
        backend = llm.make_backend(args.provider)
        backend.check(args.model)
        watcher = ClipboardWatcher()
    except (llm.LLMError, ClipboardError) as exc:
        console.print(f"[red]error:[/red] {exc}")
        return 1
    watcher.start()

    notebook = None if args.no_notes else notes.NoteBook(args.notes_dir)
    snippets = textproc.SnippetFilter(min_length=args.min_length)
    console.print(
        f"[bold]📋 select-study[/bold] — watching clipboard "
        f"(model: [cyan]{args.provider}/{args.model}[/cyan], mode: {args.mode}"
        + (f", topic: {args.topic}" if args.topic else "")
        + "). Copy text to begin, Ctrl+C to quit."
    )

    pending: str | None = None  # a copy that arrived while we were busy
    exchange: dict | None = None  # current passage awaiting note flush

    def flush_exchange() -> None:
        nonlocal exchange
        if exchange and notebook:
            path = notebook.record(
                exchange["passage"], exchange["explanation"], exchange["followups"]
            )
            console.print(f"[dim]💾 saved to {path}[/dim]")
        exchange = None

    try:
        while True:
            if pending is not None:
                raw, pending = pending, None
            else:
                raw = watcher.get(timeout=0.5)
                if raw is None:
                    if not watcher.alive():
                        detail = watcher.error or "unknown cause"
                        console.print(
                            f"[red]error:[/red] clipboard watcher exited ({detail})"
                        )
                        return 1
                    continue

            passage = textproc.clean(raw)
            skip = snippets.reason_to_skip(passage)
            if skip:
                console.print(f"[dim]— skipped copy ({skip})[/dim]")
                continue
            snippets.accept(passage)

            flush_exchange()
            console.print()
            preview = passage if len(passage) <= 600 else passage[:600] + " …"
            console.print(Panel(preview, title="Copied", style="dim", expand=False))

            conversation = llm.Conversation(backend, args.model, args.mode, args.topic)
            buf: list[str] = []
            snippet = passage if len(passage) <= 80 else passage[:80] + "…"
            try:
                explanation = stream_markdown(
                    conversation.explain(passage), buf,
                    status=f"Thinking about '{snippet}'…",
                )
            except llm.LLMError as exc:
                console.print(f"[red]error:[/red] {exc}")
                continue
            except KeyboardInterrupt:
                partial = "".join(buf)
                if partial:
                    exchange = {
                        "passage": passage,
                        "explanation": partial + "\n\n*(interrupted)*",
                        "followups": [],
                    }
                raise
            snippets.note_output(explanation)
            exchange = {"passage": passage, "explanation": explanation, "followups": []}

            while True:
                kind, payload = wait_followup_or_copy(watcher)
                if kind == "copy":
                    pending = payload
                    break
                if kind == "done":
                    break
                try:
                    answer = stream_markdown(
                        conversation.ask(payload), buf,
                        status=f"Thinking about '{payload}'…",
                    )
                except llm.LLMError as exc:
                    console.print(f"[red]error:[/red] {exc}")
                    continue
                except KeyboardInterrupt:
                    partial = "".join(buf)
                    if partial:
                        exchange["followups"].append(
                            (payload, partial + "\n\n*(interrupted)*")
                        )
                    raise
                snippets.note_output(answer)
                exchange["followups"].append((payload, answer))
            flush_exchange()
    except KeyboardInterrupt:
        console.print()
    finally:
        flush_exchange()
        watcher.stop()
    console.print("[bold]👋 happy studying[/bold]")
    return 0


def main() -> None:
    sys.exit(run(parse_args()))


if __name__ == "__main__":
    main()
