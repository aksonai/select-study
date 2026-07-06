# Usage

`select-study` is a terminal study assistant. While it runs, copy any passage
(Ctrl+C) in any PDF or EPUB reader — the tool grabs it from the Wayland
clipboard, cleans up PDF copy artifacts, and streams an explanation from a
local Ollama model into your terminal.

## Requirements

| Requirement | Notes |
|---|---|
| Linux + Wayland | Clipboard access uses `wl-paste` |
| `wl-clipboard` | `sudo apt install wl-clipboard` |
| A model | Ollama running locally with a model pulled, **or** a Gemini API key |
| Python 3.10+ | Developed against 3.14 |

## Install

```bash
cd ~/Desktop/select-study
python3 -m venv .venv
.venv/bin/pip install -e .
```

This registers the `select-study` command inside the venv
(`.venv/bin/select-study`, or plain `select-study` after `source .venv/bin/activate`).

## Running

```bash
.venv/bin/select-study                          # defaults: ollama/gemma4:latest, explain mode
.venv/bin/select-study --topic "thermodynamics" # tell the model what subject you study
.venv/bin/select-study --mode eli5              # simplest-possible explanations
.venv/bin/select-study --mode summarize         # bullet-point summaries
.venv/bin/select-study --model llama3.2:3b      # any pulled Ollama model
.venv/bin/select-study --no-notes               # don't write notes files
.venv/bin/select-study --min-length 40          # ignore copies shorter than 40 chars
.venv/bin/select-study --notes-dir ~/study      # notes location (default: ./notes)
```

## Providers

Two backends are supported, selected with `--provider` (or auto-detected
from the model name):

| Provider | Default model | Needs |
|---|---|---|
| `ollama` (default) | `gemma4:latest` | local Ollama server running |
| `gemini` | `gemini-2.5-flash` | `pip install -e ".[gemini]"` + `GEMINI_API_KEY` |

```bash
# Gemini API instead of a local model
export GEMINI_API_KEY=...        # https://aistudio.google.com/apikey
select-study --provider gemini          # gemini-2.5-flash
select-study --model gemini-2.5-pro     # a gemini-* model implies --provider gemini
```

`GOOGLE_API_KEY` is also accepted. Note that with Gemini your copied
passages leave the machine — use Ollama if the material must stay local.

## Workflow

1. Start `select-study` in a terminal, open your book in any reader next to it.
2. Select and copy a paragraph. Within about a second the cleaned passage
   appears in a panel, a `Thinking about '…'` spinner shows while the model
   warms up (slow local models can take 30–60 s to the first token), and the
   explanation then streams in below it.
3. After the explanation you can:
   - **type a follow-up question** and press Enter — the model still has the
     passage in context, and you can keep asking;
   - **press Enter on an empty line** to go back to watching the clipboard;
   - **just copy the next paragraph** — the tool abandons the prompt and
     explains the new passage.
4. Ctrl+C quits. If you interrupt mid-generation, the partial explanation is
   still saved to notes, marked `*(interrupted)*`.

## What gets ignored

A copy is skipped (with a dimmed one-line notice) when it is:

- shorter than `--min-length` (default 20 characters),
- identical to the previous copy,
- a bare URL or file path,
- a snippet of the tool's own last output (so quoting the explanation
  elsewhere doesn't trigger a new explanation),
- whatever was already on the clipboard when the tool started.

## Notes files

Every completed exchange is appended to `notes/YYYY-MM-DD.md`:

```markdown
# Study notes — 2026-07-06

## 18:56

> The copied passage, as a blockquote.

The model's explanation.

**Q: your follow-up question**

The model's answer.
```

One file per day; review or grep them later, or feed them into a
spaced-repetition workflow.

## Explanation modes

| Mode | Style |
|---|---|
| `explain` (default) | Patient tutor: plain restatement, jargon defined, one example or analogy |
| `eli5` | For a curious twelve-year-old, everyday analogies, no jargon |
| `summarize` | 2–4 bullet points of key claims plus why it matters |

Modes are just different system prompts — add your own in
`src/select_study/prompts.py` (`MODES` dict) and they appear in `--mode`
automatically.

## Performance

Explanation speed is entirely the model's. `gemma4:latest` (9.6 GB) takes
roughly a minute per passage on this machine (it doesn't fit in GPU memory,
so it runs mostly on CPU). For faster turnaround either pull a smaller local
model (`ollama pull llama3.2:3b`, then `select-study --model llama3.2:3b`) or use
the Gemini API (`select-study --provider gemini`).
