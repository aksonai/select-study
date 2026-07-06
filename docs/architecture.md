# Architecture

```
clipboard (wl-paste poll)          Ollama server (localhost:11434)
        │                                   ▲
        ▼                                   │ streamed chat
┌─ clipboard.py ─┐   queue   ┌─ cli.py ────┴─────────────┐
│ poll thread    │ ────────► │ main event loop           │
└────────────────┘           │  clean → filter → explain │
                             │  → follow-ups → notes     │
                             └──┬────────┬───────────┬───┘
                                ▼        ▼           ▼
                          textproc.py  llm.py     notes.py
                                       prompts.py
```

## Modules

### `clipboard.py` — clipboard watcher
A background thread polls `wl-paste -n -t text` every 0.7 s and pushes
changed contents onto a `queue.Queue`. The content present at startup is
recorded as baseline and never reported.

**Why polling, not `wl-paste --watch`:** watch mode requires the wlroots
`data-control` protocol, which GNOME's compositor (Mutter) does not
implement — it fails with *"Watch mode requires a compositor that supports
the wlroots data-control protocol"*. Polling via a short-lived `wl-paste`
process is compositor-agnostic; ~1.4 process spawns per second is negligible.

Polling cannot distinguish "user copied the exact same text again" from "no
change" — acceptable, since the duplicate filter would skip it anyway.

### `textproc.py` — cleanup and junk filters
`clean()` normalizes PDF copy artifacts before the model sees the text:

- rejoins words hyphenated across line breaks (`exam-\nple` → `example`)
- collapses single newlines (layout) into spaces, keeps blank lines
  (real paragraph breaks) as `\n\n`
- replaces typographic ligatures (ﬁ ﬂ ﬀ …), soft hyphens, smart quotes
- collapses runs of spaces/tabs

`SnippetFilter.reason_to_skip()` returns a human-readable reason (shown
dimmed in the UI) or `None`. It tracks the previous accepted snippet and the
last explanation printed (`note_output()`), so copies of the tool's own
output are ignored.

### `prompts.py` / `llm.py` — chat backends
`prompts.MODES` maps mode name → system prompt; `--topic` appends subject
context.

`llm.py` defines two interchangeable backends behind the same two-method
interface (`check(model)` fails fast at startup; `stream(model, messages)`
yields response chunks):

- **`OllamaBackend`** — local server via the `ollama` package; verifies the
  server is up and the model pulled.
- **`GeminiBackend`** — Google Gemini API via the optional `google-genai`
  package (`pip install -e ".[gemini]"`); reads `GEMINI_API_KEY` /
  `GOOGLE_API_KEY` from the environment and converts the shared
  system/user/assistant message format into Gemini's
  `system_instruction` + `Content(role="user"|"model")` shapes.

`make_backend(provider)` constructs one; `DEFAULT_MODELS` maps provider →
default model. Provider selection lives in `cli.run()`: explicit
`--provider`, else `gemini` if the model name starts with `gemini`, else
`ollama`.

`llm.Conversation` holds one passage's message history (provider-neutral
format) and delegates streaming to its backend. `explain()` sends the
passage; `ask()` sends follow-ups into the same history, so the model keeps
context. The accumulated reply is appended to the history in a `finally`
block so an interrupted stream still leaves a consistent history.

### `notes.py` — study log
`NoteBook.record()` appends one exchange (passage as blockquote, explanation,
follow-up Q&As) under a `## HH:MM` heading in `notes/YYYY-MM-DD.md`, creating
the directory and the day's `# Study notes` header on first write.

### `cli.py` — event loop and UI
`run()` is a single-threaded loop over clipboard entries (the only other
thread is the clipboard poller):

1. get next entry (0.5 s timeout so Ctrl+C stays responsive and a dead
   watcher is detected),
2. `textproc.clean()` → `SnippetFilter` → skip or accept,
3. show the passage in a rich `Panel`, then a `Thinking about '…'` spinner
   (`console.status`) until the first token arrives, then stream the
   explanation as live-rendered markdown (`rich.live.Live` + `Markdown`),
4. follow-up phase, then flush the exchange to notes.

**The follow-up prompt never blocks clipboard handling.**
`wait_followup_or_copy()` alternates between checking the clipboard queue
and `select.select([sys.stdin], ..., 0.2)`: a typed line becomes a follow-up,
a new copy abandons the prompt (returned as `pending` and processed next
iteration), an empty line returns to watching. When stdin is not a TTY
(background/scripted runs) the prompt is skipped entirely.

**Interrupt safety:** streamed chunks are collected in a buffer; on
KeyboardInterrupt mid-generation the partial text is stored in the current
exchange (marked `*(interrupted)*`) and the `finally` path flushes it to
notes before exit.

## Design decisions

- **No async framework.** One poller thread + one `select`-based wait covers
  the concurrency needs; everything else is sequential.
- **Two core dependencies only**: `ollama` (official client) and `rich`
  (streaming markdown UI); `google-genai` is an optional extra for the
  Gemini backend. Clipboard access shells out to `wl-paste` rather than
  adding `pyperclip`, which would itself require `wl-clipboard`.
- **Fresh conversation per passage.** Keeps prompts small and answers
  focused; follow-ups share the passage's context, the next copy starts
  clean.
- **Notes flushed at exchange boundaries** (next copy / empty Enter / exit),
  so follow-up Q&As land in the same note entry as their passage.

## Testing

No test suite yet. Verified manually (see git-less project — rerun as needed):

- `textproc`: hyphenation, ligature, line-join and all filter branches via a
  `python -c` script.
- `llm`: standalone streamed explanation against the live server.
- `notes`: two records into a temp dir, checked markdown output.
- End-to-end: `learn` run headless with `--notes-dir` in a scratch dir,
  passages injected with `wl-copy`, output log and notes file asserted.
