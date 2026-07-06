# Troubleshooting

## `error: wl-paste not found`
Install the Wayland clipboard utilities:

```bash
sudo apt install wl-clipboard
```

## `error: Cannot reach the Ollama server`
The Ollama server isn't running or isn't on the default port. Check:

```bash
curl http://localhost:11434/api/version   # should return a version JSON
ollama serve                              # start it if not running
```

## `error: Model '…' not found`
The model isn't pulled. List what you have and pull the one you want:

```bash
ollama list
ollama pull gemma4:latest
```

## `error: No API key found` (Gemini)
Export a key before starting (get one at https://aistudio.google.com/apikey):

```bash
export GEMINI_API_KEY=...
select-study --provider gemini
```

## `error: The google-genai package is not installed`
The Gemini backend is an optional extra:

```bash
.venv/bin/pip install -e ".[gemini]"
```

## `error: Cannot use Gemini model '…'`
The model name is wrong or your key lacks access. List models available to
your key:

```bash
curl -s "https://generativelanguage.googleapis.com/v1beta/models?key=$GEMINI_API_KEY" | grep '"name"'
```

## `error: clipboard watcher exited (…)`
The clipboard poller gave up after 5 consecutive `wl-paste` failures; the
real cause is shown in parentheses (e.g. a timeout because the clipboard
owner stopped responding). One-off hiccups are retried automatically and
never kill the watcher. If it persists, run `wl-paste -n -t text` by hand
and see what it says.

## Copies are not picked up
- The tool polls the **Wayland** clipboard. Check you are on a Wayland
  session: `echo $XDG_SESSION_TYPE` should print `wayland`. On X11 sessions
  `wl-paste` cannot see the clipboard — the tool would need `xclip`
  support added.
- Only text is watched. Copying images or rich-content-only selections is
  ignored.
- Whatever was on the clipboard **before** `select-study` started is treated as
  baseline and deliberately not explained — copy something new.
- Very short selections are filtered; lower the threshold with
  `--min-length 5` if you want single terms explained.

## Explanations are slow
That's the model, not the tool. `gemma4:latest` takes on the order of a
minute per passage on modest hardware. Options:

```bash
ollama pull llama3.2:3b
select-study --model llama3.2:3b
```

Smaller models answer in seconds; quality is usually fine for
explain-this-paragraph work.

## The follow-up prompt seems stuck
It isn't — it waits for *either* typed input or a new copy. Press Enter on
an empty line to return to watching, or just copy the next passage.

## Notes file missing an exchange
Notes are flushed when an exchange ends (next copy, empty Enter, or quit).
If the process is killed hard (`kill -9`) mid-exchange, that exchange is
lost. A normal Ctrl+C — even mid-generation — saves what has streamed so
far, marked `*(interrupted)*`.

## Garbled characters in passages
`textproc.clean()` fixes common PDF artifacts (ligatures ﬁ/ﬂ, soft hyphens,
line-break hyphenation). If your reader produces others, add replacements to
`LIGATURES` in `src/select_study/textproc.py`.

## Wayland watch mode error (development note)
If you change `clipboard.py` to use `wl-paste --watch` and see
*"Watch mode requires a compositor that supports the wlroots data-control
protocol"* — that's why the tool polls instead. GNOME's Mutter doesn't
implement that protocol; polling works everywhere.
