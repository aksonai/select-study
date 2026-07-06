# select-study

A terminal study assistant. Run it, then read any PDF/EPUB in any application —
every time you copy a passage (Ctrl+C), `select-study` grabs it from the clipboard,
cleans up the PDF line-break mess, and streams an explanation from a local
Ollama model into your terminal. You can ask follow-up questions about each
passage, and everything is saved to per-day markdown notes.

## Requirements

- Linux with Wayland, plus `wl-clipboard`:
  `sudo apt install wl-clipboard`
- [Ollama](https://ollama.com) running locally with a model pulled
  (default: `gemma4:latest`), **or** a Google Gemini API key
- Python 3.10+

## Install

```bash
cd ~/Desktop/select-study
python3 -m venv .venv
.venv/bin/pip install -e .
```

## Usage

```bash
.venv/bin/select-study                          # defaults: local ollama, gemma4, explain mode
.venv/bin/select-study --topic "thermodynamics" # give the model subject context
.venv/bin/select-study --mode eli5              # simplest-possible explanations
.venv/bin/select-study --mode summarize         # bullet-point summaries
.venv/bin/select-study --model qwen2.5-coder:7b # different Ollama model
.venv/bin/select-study --no-notes               # don't write notes files
```

### Using the Google Gemini API instead of local Ollama

```bash
.venv/bin/pip install -e ".[gemini]"     # once
export GEMINI_API_KEY=...                # from https://aistudio.google.com/apikey
.venv/bin/select-study --provider gemini                  # default: gemini-2.5-flash
.venv/bin/select-study --model gemini-2.5-pro             # gemini-* models auto-select the provider
```

Then switch to your reader and copy a paragraph. In the terminal:

- the cleaned passage appears in a panel, followed by a streamed explanation;
- type a follow-up question and press Enter — the model keeps the passage in context;
- press Enter on an empty line, or just copy the next paragraph, to move on;
- Ctrl+C quits.

Copies are ignored when they are shorter than `--min-length` (default 20
characters), identical to the previous copy, a bare URL/path, or text copied
from `select-study`'s own output.

## Notes

Each exchange (passage, explanation, follow-up Q&As) is appended to
`notes/YYYY-MM-DD.md` (change the location with `--notes-dir`).

## Documentation

- [docs/usage.md](docs/usage.md) — install, flags, workflow, modes, notes format
- [docs/architecture.md](docs/architecture.md) — module breakdown, data flow, design decisions
- [docs/troubleshooting.md](docs/troubleshooting.md) — common errors and fixes
