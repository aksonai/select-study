---
name: select-study-app
description: How to run, test, and develop the `select-study` CLI in this repo — a Wayland clipboard-watching study assistant that explains copied PDF/EPUB text via Ollama or the Gemini API. Use when running the app, verifying changes, or debugging clipboard/model issues.
---

# Developing and testing `select-study`

`select-study` watches the Wayland clipboard; every new copy is cleaned
(`textproc.clean`), filtered (`SnippetFilter`), explained by a streaming LLM
backend (`llm.py`: Ollama or Gemini), shown via rich, and appended to
per-day markdown notes (`notes.py`). Full design: `docs/architecture.md`.

## Setup and run

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[gemini]"
.venv/bin/select-study                    # ollama/gemma4:latest (needs ollama serve)
.venv/bin/select-study --provider gemini  # needs GEMINI_API_KEY exported
```

Editable install: code changes apply on next start, no reinstall. A running
`select-study` process must be restarted to pick them up.

## Headless end-to-end test (no PDF reader needed)

```bash
OUT=$(mktemp -d)
.venv/bin/select-study --notes-dir $OUT/notes < /dev/null > $OUT/log 2>&1 &
sleep 2
wl-copy "Some paragraph of at least twenty characters to explain."
# wait for generation (gemma4 ≈ 60s on this machine), then:
wl-copy "short"        # filtered copy — also forces the note flush
sleep 4; kill -INT %1
cat $OUT/log; cat $OUT/notes/*.md
```

Facts the test relies on:
- stdin not a TTY → follow-up prompt is skipped; after an explanation the
  loop blocks until the *next* copy, which is when notes flush — hence the
  second `wl-copy`.
- Clipboard content present at startup is baseline and never explained;
  always `wl-copy` *after* the program starts.
- Copies under `--min-length` (default 20 chars) are skipped with a dimmed
  notice — useful as a cheap "is the watcher alive" probe.

## Gotchas (learned the hard way)

- **No `wl-paste --watch` on GNOME**: Mutter lacks the wlroots data-control
  protocol; `clipboard.py` polls `wl-paste -n -t text` every 0.7 s instead.
  Don't "optimize" back to watch mode.
- Transient `wl-paste` failures are retried; the watcher only dies after 5
  consecutive failures and reports the real exception via `watcher.error`.
- `rich.console.status` (the "Thinking about…" spinner) is invisible when
  stdout is not a TTY — absence from a log file is not a bug. Force with
  `FORCE_COLOR=1 TTY_COMPATIBLE=1` when asserting on it.
- gemma4 runs 68% CPU / 32% GPU here (10 GB model, small GPU): ~60 s per
  answer. For quick iteration use `--model llama3.2:3b` (if pulled) or
  `--provider gemini`.
- Quick component checks without the clipboard: import `select_study.textproc` /
  `select_study.llm` / `select_study.notes` directly in `.venv/bin/python` snippets;
  `llm.Conversation(backend, model, mode, topic)` streams standalone.

## File map

| File | Owns |
|---|---|
| `src/select_study/cli.py` | arg parsing, event loop, rich UI, interrupt-safe note flushing |
| `src/select_study/clipboard.py` | polling watcher thread → `queue.Queue` |
| `src/select_study/textproc.py` | PDF copy cleanup + skip filters |
| `src/select_study/llm.py` | `OllamaBackend`, `GeminiBackend`, `Conversation`, `DEFAULT_MODELS` |
| `src/select_study/prompts.py` | mode → system prompt (`MODES` dict; add modes here) |
| `src/select_study/notes.py` | per-day markdown study log |
