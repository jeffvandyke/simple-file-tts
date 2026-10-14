# simple-file-tts — Architecture (v1)

Read text files aloud with a good local voice: from the terminal, or from the cursor in Neovim.
Playback starts within a few seconds, keeps up in real time, and runs on CPU only.

## Principles

1. **One engine, two front-ends.** All logic (text cleanup, chunking, synthesis, playback,
   seeking) lives in one Python program. The CLI and the Neovim plugin are thin layers over it,
   so they always behave the same.
2. **Segments are the unit of everything.** A segment is the piece of text that gets rendered,
   highlighted, and skipped or sought to. The first one plays while the rest render, which keeps
   startup fast. Today a segment is a sentence, with long ones split. That's one chunking strategy
   among several (clauses, lines, paragraphs, fixed sizes), and `text.segment()` is the only place
   that decides. The player and front-ends only see segments, so a different strategy is a
   one-file change.
3. **Simple rules over clever ones.** If a behavior takes more than one sentence to document,
   cut it or simplify it. Odd edge cases get a predictable result, not special handling.
4. **Boring, cross-platform dependencies.** Everything is pip-installable and runs on Linux,
   macOS and Windows. `uv` handles Python versions and environments so users don't have to.

---

## What users see (README draft, also the acceptance criteria)

### Install

```sh
uv tool install simple-file-tts        # or: pipx install simple-file-tts
```

```lua
-- Neovim (lazy.nvim). Needs `uv` on PATH; no separate CLI install required.
{ "<owner>/simple-file-tts", build = "uv sync --frozen", opts = {} }
```

No system packages needed. The voice model (120 MB) downloads once on first use and is shared by
the CLI and Neovim. The command is `simple-file-tts`, or `sftts` for short.

### Use (CLI)

```sh
sftts notes.md
cat notes.md | sftts                           # stdin works like a file; `-` also works
sftts --voice bm_george --speed 1.2 README.md
sftts --list-voices
```

```
 simple-file-tts · notes.md · af_heart · 1.0x

   What came before, dimmed.
 ▶ The part being read right now, wrapped to the terminal width.
   What comes next, dimmed.

 ━━━━━━━━━━━━━━━━━━━━━──────────────────  34/210 · ~6 min left
 space pause · ←/→ skip · ↑/↓ paragraph · 0–9 jump to 0–90% · +/- speed · q quit
```

### Use (Neovim)

| Command | Does |
|---|---|
| `:TTS` | Read from the cursor to the end of the buffer (from visual mode: just the selection) |
| `:TTS pause` | Pause / resume |
| `:TTS stop` | Stop |
| `:TTS next` / `:TTS prev` | Skip forward / back |
| `:TTS voice <name>` | Change voice (tab-completes) |
| `:TTS speed <n>` | Change speed, e.g. `1.2` |

The part being read is highlighted (`SimpleFileTtsCurrent`, linked to `Visual`). A small progress
window shows in the bottom-right corner, and `require("simple-file-tts").status()` gives the same
line for your statusline: `▶ 34/210 ━━━━━━──── ~6m · af_heart 1.0x`. `:checkhealth simple-file-tts`
checks the setup.

A charwise selection reads exactly what's selected; linewise and block selections read whole lines.

```lua
opts = {
  voice = "af_heart",   -- default: the config file's, else af_heart
  speed = 1.0,          -- default: the config file's, else 1.0
  follow = true,        -- move the cursor along with the reading (normal mode only)
  float = true,         -- corner progress window
}
```

#### Suggested keymaps

The plugin sets no keymaps. These five work like a media player's buttons, under `<leader>m`
("media"). As of October 2026, `<leader>m` isn't used by the defaults of LazyVim, kickstart.nvim,
NvChad or AstroNvim, except NvChad's `<leader>ma`, which this set doesn't use. To see whether your
own config uses it, run `:map <leader>m`. Any other free letter works the same way.

| Keys | Does |
|---|---|
| `<leader>mm` | Read from the cursor; in visual mode, read the selection |
| `<leader>mp` | Pause / resume |
| `<leader>ms` | Stop |
| `<leader>mn` / `<leader>mN` | Next / previous part (like `n` / `N` for search results) |

With lazy.nvim, put them in the plugin spec:

```lua
{
  "<owner>/simple-file-tts",
  build = "uv sync --frozen",
  opts = {},
  keys = {
    { "<leader>mm", "<cmd>TTS<cr>", mode = { "n", "x" }, desc = "Read aloud" },
    { "<leader>mp", "<cmd>TTS pause<cr>", desc = "Pause/resume reading" },
    { "<leader>ms", "<cmd>TTS stop<cr>", desc = "Stop reading" },
    { "<leader>mn", "<cmd>TTS next<cr>", desc = "Read the next part" },
    { "<leader>mN", "<cmd>TTS prev<cr>", desc = "Read the previous part" },
  },
}
```

Anywhere else (`init.lua`):

```lua
vim.keymap.set({ "n", "x" }, "<leader>mm", "<cmd>TTS<cr>", { desc = "Read aloud" })
vim.keymap.set("n", "<leader>mp", "<cmd>TTS pause<cr>", { desc = "Pause/resume reading" })
vim.keymap.set("n", "<leader>ms", "<cmd>TTS stop<cr>", { desc = "Stop reading" })
vim.keymap.set("n", "<leader>mn", "<cmd>TTS next<cr>", { desc = "Read the next part" })
vim.keymap.set("n", "<leader>mN", "<cmd>TTS prev<cr>", { desc = "Read the previous part" })
```

Each subcommand is also a Lua function (`require("simple-file-tts").read`, `.pause`, `.stop`,
`.next`, `.prev`, `.voice(name)`, `.speed(n)`) for anyone who prefers those.

### Configure once for both

`~/.config/simple-file-tts/config.toml` (platform equivalent on macOS and Windows):

```toml
voice = "af_heart"
speed = 1.0
# model = "full"   # 326 MB instead of 92 MB; slightly better for some voices
```

Flags and Neovim `opts` override the file. The file overrides the built-in defaults.

---

## System overview

```
                ┌──────────────────── simple-file-tts (Python) ─────────────────────┐
 file / stdin ─►│ cli.py ──► tui.py (screen + keys)                                 │
                │    │                                                              │
                │    └──────┐        text.py                engine.py               │
                │           ├──► segment(text) ──► Player ◄──► Kokoro (onnxruntime) │
 Neovim (Lua) ─►│ rpc.py ───┘   [Segment, ...]     │                                 │
   ◄── events ──│ (JSON lines on stdin/stdout)     ├─ synth thread: renders i..i+3   │
                │                                  └─ miniaudio pulls frames ─► 🔊   │
                └───────────────────────────────────────────────────────────────────┘
```

* **CLI:** `cli.py` reads the input, `text.py` splits it into segments, and `tui.py` drives a
  `Player` and redraws on its events.
* **Neovim:** the Lua plugin starts the same program in `--rpc` mode and keeps it running for the
  whole session, so the model loads once. Lua sends the buffer text and cursor position. Python
  replies with the segment ranges and "now playing segment N" events, and Lua only draws.

## Repository layout (one repo, both front-ends)

```
simple-file-tts/
├── pyproject.toml              # Python package; entry points `simple-file-tts` and `sftts`
├── uv.lock                     # committed: the Neovim plugin runs with --frozen
├── LICENSE                     # GPL-3.0-or-later
├── spike/                      # step-0 measurements (RESULTS.md); delete once v0.1 ships
├── src/simple_file_tts/
│   ├── cli.py      ~135 lines  # args, read file/stdin, pick screen or headless
│   ├── config.py   ~50         # defaults < config.toml < flags/opts
│   ├── text.py     ~150        # markdown cleanup + chunking into segments (pure, stdlib only)
│   ├── engine.py   ~135        # Kokoro wrapper, model download + cache, FakeEngine
│   ├── player.py   ~195        # render-ahead, playback, pause/seek, events
│   ├── audio.py    ~90         # miniaudio output, NullAudio for tests
│   ├── tui.py      ~140        # rich Live screen, key handling, ↑/↓ and 0–9 navigation
│   ├── keys.py     ~90         # single keys from /dev/tty (Unix) or the console (Windows)
│   ├── check.py    ~75         # --check: one line per check, with a fix for each problem
│   └── rpc.py      ~195        # --rpc: JSON lines for editors, rows and byte columns
├── lua/simple-file-tts/
│   ├── init.lua    ~325        # setup(), :TTS, selection, highlight, float, status()
│   ├── client.lua  ~90         # find and start the core, JSON lines in/out
│   └── health.lua  ~40         # :checkhealth (wraps `simple-file-tts --check`)
├── plugin/simple-file-tts.lua  # registers :TTS, loads the rest lazily
└── tests/                      # pytest; test_nvim.py runs nvim_smoke.lua in headless Neovim
```

That is about 1,370 lines of Python and 475 of Lua, measured. The first estimate was 1,150 and
280. The growth is docstrings, error messages, `--check`, and StyLua's one-statement-per-line
formatting, not extra features. If a module grows well past its estimate, it's probably
handling an edge case it shouldn't.

---

## Components

### text.py — what gets spoken (pure functions, no dependencies)

`segment(text: str) -> list[Segment]`

```python
@dataclass
class Segment:
    start: int  # char offset into the original text (used for highlighting)
    end: int
    speech: str  # cleaned text sent to the TTS engine (shown in the TUI)
    block: int  # paragraph / heading / list-item number (↑/↓ navigation, extra pause)
```

**Pass 1: blocks (line-based, on the original text).**
- YAML front matter (`---` … `---` at the top of the file) is skipped.
- Fenced code blocks (```` ``` ```` / `~~~`) are skipped entirely.
- A blank line ends a block. A heading (always one line), list item or table row starts a new
  block. Any other line continues the current block, so soft-wrapped lines and multi-line
  blockquotes join up.
- Thematic breaks, setext underlines (`---`, `***`, `===`) and table separator rows are silent.

**Pass 2: segments within a block (today: sentences).** Split after `.` `!` `?` `…` (plus any closing quote or
bracket) when followed by whitespace. If a sentence is over 300 characters, split it at the last
`,` `;` `:` before 300, or at whitespace if there isn't one. A wrong split (e.g. after "e.g.")
only adds a short pause, so we don't try to detect abbreviations.

**Pass 3: cleanup into `speech`.** This step runs on each segment's own text, so spans stay exact.
- `[text](url)` → text · `![alt](src)` → alt · bare URLs → "link" · `&amp;` → `&`
- remove heading `#`, `>`, list markers (bullets, numbers, task boxes), footnote references,
  `**` `__` `*` `~~`, backticks (inline code content is kept), HTML tags. Table pipes become
  commas.
- collapse whitespace; drop segments with nothing speakable left
- a segment with no closing punctuation (headings, list items) gets a period, so it's spoken with
  a sentence's falling tone

Cleanup always runs, for every input. For non-markdown text it changes almost nothing, which saves
us a `--markdown` flag.

### engine.py — text → audio

```python
class Engine(Protocol):
    sample_rate: int

    def voices(self) -> list[str]: ...
    def synth(self, text: str, voice: str, speed: float) -> np.ndarray: ...  # float32 mono
```

- **KokoroEngine** wraps `kokoro-onnx` (Kokoro-82M on onnxruntime, 24 kHz). The language follows
  the voice's first letter (`a`→en-us, `b`→en-gb, `e`→es, `f`→fr-fr, `h`→hi, `i`→it, `p`→pt-br),
  so users only ever choose a voice.
- **Model files** come from the kokoro-onnx GitHub release (`model-files-v1.0`), are pinned by
  SHA-256 (see `spike/RESULTS.md`), and are stored in the user cache dir (`platformdirs`). The
  default is the int8 model (92 MB). `model = "full"` uses fp32 (326 MB). The voices file (28 MB)
  is needed either way. The download shows a progress bar (CLI) or `status` events (RPC), writes
  to a temp file and renames it when complete. If the download is interrupted, the next run starts
  it again.
- **Threads:** onnxruntime is capped at 4 threads. The spike showed more threads add no speed, and
  the cap leaves the rest of the CPU for the user.
- **FakeEngine** (`--engine fake`, hidden) returns silence sized to the text length. It's used by
  tests and CI, and for checking the plumbing without the model.

### player.py — the core

```python
class Player:
    def __init__(self, engine, segments, voice, speed, audio=None): ...
    events: queue.SimpleQueue        # (kind, data); the front-end drains it
    def play(self, index=0)          # call once
    def toggle_pause(self)
    def seek(self, index)            # next/prev/paragraph/percent all reduce to seek()
    def skip(self, by)
    def configure(self, voice=None, speed=None)   # restarts the current segment with new settings
    def close(self)                  # waits for a render in flight (exiting mid-render aborts onnxruntime)
    # events: playing(index, total, left), buffering, paused, resumed, finished, stopped, error(text)
```

One thread of ours renders audio, and miniaudio's own audio thread plays it. A single lock
protects the shared state: the cache, `current`, and the read position.

- **Synth thread:** renders the first segment in `[current, current+3]` that isn't cached, then
  evicts anything outside `[current-1, current+3]`. Segments that end a block get 0.3 s of
  silence appended, so headings and paragraphs breathe. Sentences are short, so a render that's
  already running is never cancelled: it just finishes and lands in the cache (or is evicted).
- **Playback:** miniaudio calls a generator on its audio thread to ask for N frames. We copy from
  `cache[current]` at the read position and move on to the next segment mid-request when one ends.
  If the next segment isn't rendered yet, we return silence and emit `buffering`. This should
  never happen at measured speeds. The callback only copies arrays. It reports a segment change by
  putting an event on a queue, which the front-end drains, so no UI or I/O work runs on the audio
  thread.
- **Controls** (measured in the spike):

  | control | how | latency |
  |---|---|---|
  | pause | stop the device | < 1 ms |
  | resume | start it again with the same generator | < 10 ms |
  | seek / next / prev | move the read position under the lock | ≤ 40 ms (one buffer) |

  No control waits on the audio thread.
- **Time left** = characters remaining × a running average of seconds-per-character from the
  audio rendered so far, divided by speed.
- **Audio output** is one small class (`start`, `stop`, `close`) so tests can swap in `NullAudio`
  (`--audio null`, hidden). It pulls frames at real-time pace without a sound card.

onnxruntime releases the GIL during inference, so the UI and RPC threads stay responsive while
audio renders.

### cli.py + tui.py — terminal front-end

- **Input:** `simple-file-tts FILE`, `simple-file-tts -`, or no file argument with stdin piped. With
  no input and stdin a terminal, it prints usage. All input is read before playback starts
  (following input as it grows isn't supported).
- **Keys:** these come from the terminal even when stdin is a pipe (Unix: `/dev/tty` in cbreak mode,
  like `less`; Windows: `msvcrt`, which reads the console directly).
- **Headless:** if stdout isn't a terminal, `--quiet` is given, or there's no terminal to read keys
  from, it plays straight through with no screen and prints only errors. Ctrl-C stops it.
- **Screen:** a `rich` Live display (handles wrapping, colors, Windows consoles). It shows the file
  name, voice and speed, the previous/current/next segment (neighbours cut to one line), a
  progress bar with time left, and the key hints. It's drawn in place below the prompt, not full
  screen, and disappears on exit.
- **Keys:** space · ←/→ (h/l) · ↑/↓ (k/j) by block · `0`–`9` → seek to 0–90% · `+`/`-` speed ±0.1 ·
  `q`/Esc. ↑ goes to the start of the current block first, like "previous track". The screen moves
  as soon as a key is pressed. Progress events that were queued before a jump are ignored, so the
  screen doesn't flick back.
- **Exit codes:** 0 finished or quit · 1 error · 2 usage · 130 interrupted.
- **`--check`:** prints the version and platform, then one line each for config, audio backend,
  voices file, model file, voice, speech (a real render, reported as × real time on this machine)
  and keyboard. Each problem comes with a one-line fix, and the exit code is 1 if there are any.
  Neovim's `:checkhealth` runs the same check.

### rpc.py — protocol for Neovim (and any other editor)

`simple-file-tts --rpc` speaks JSON, one object per line: commands on stdin, events on stdout.
Rows are 0-based, cols are byte offsets, and ends are exclusive, exactly what
`nvim_buf_set_extmark` takes.

Editor → core:
```json
{"cmd":"load","text":"…","cursor":[12,4],"offset":[0,0],"voice":"af_heart","speed":1.0}
{"cmd":"pause"}                        // toggles
{"cmd":"skip","by":1}                  // next / prev
{"cmd":"seek","to":40}                 // absolute segment index
{"cmd":"set","voice":"bf_emma","speed":1.2}
{"cmd":"stop"}
{"cmd":"voices"}
```

Core → editor:
```json
{"event":"ready","version":"0.1.0","protocol":1}
{"event":"status","text":"downloading voices-v1.0.bin (one time only) 42%"}
{"event":"loaded","ranges":[[0,0,0,57],[0,58,1,20]],"start":12}
{"event":"playing","index":12,"total":210,"left":372,"voice":"af_heart","speed":1.0}
{"event":"buffering"} {"event":"paused"} {"event":"resumed"} {"event":"finished"} {"event":"stopped"}
{"event":"voices","voices":["af_heart","af_bella","…"]}
{"event":"error","text":"…"}
```

- **Whole buffer:** `load` with the full buffer text and the cursor position. Playback starts at
  the segment containing the cursor (or the next one after it), and `prev` can still go back
  above it.
- **Selection:** `load` with just the selected text, plus `offset` = where the selection starts.
  The core shifts the returned ranges so they point into the buffer. `cursor` and `offset`
  default to `[0,0]`, and `voice` and `speed` to the config file's.
- **Order:** a new `load` replaces the current reading, and its `stopped` always arrives before
  the new `loaded`.
- **Errors** never end the core. A bad command, an unknown voice or "nothing to read" each come
  back as one `error` event. `set` checks its values even when nothing is playing, so a typo
  shows at once.
- **Clean stdout:** the core points its file descriptor 1 at stderr and keeps a private copy for
  events, so a stray print from a library can't break the protocol.
- **Exit:** stdin closing (EOF) makes the core exit. Neovim also stops its jobs when it exits, so
  there are no leftover processes.
- **Version check:** `protocol` in `ready` lets Lua warn on a mismatch. That can only happen with
  a user-supplied `cmd`.

### Lua plugin

- **Starting the core:** spawned on the first `:TTS` (or voice completion), then kept running so
  the model loads once. Which command it runs:
  1. `opts.cmd` + `--rpc` if set, e.g. `cmd = { "simple-file-tts" }`;
  2. else `uv run --frozen --project <plugin dir> simple-file-tts --rpc`, so the Python code is the
     same checkout as the Lua code and their versions can't drift;
  3. else `simple-file-tts --rpc` from PATH.

  The lazy.nvim `build = "uv sync --frozen"` step installs dependencies ahead of time. Plugin
  managers without a build step still work: `uv run` installs them on the first start, and if
  the core isn't ready after 3 seconds a message says why it's slow. If the core exits with an
  error, its last lines of stderr are shown.
- **What gets sent:** `:TTS` sends the whole buffer and the cursor. From visual mode (or
  `:'<,'>TTS`), a charwise selection is sent as exactly the selected text (`getregion`), and
  linewise and block selections as whole lines. A plain range like `:3,8TTS` reads those lines.
- **Highlighting:**
  - On `loaded`, Lua creates one extmark per segment range. Extmarks move with buffer edits, so
    the highlight stays on the right text even if you edit while listening. The audio still uses
    the text as it was when reading started; to pick up edits, run `:TTS` again.
  - On `playing`, the highlight (`SimpleFileTtsCurrent`, linked to `Visual`) moves to wherever
    that segment's extmark is now.
  - With `follow`, the cursor moves there too, but only when that buffer is in the current window
    and Vim is in normal mode.
  - On `finished`, the highlight and progress window go but the marks stay, so `:TTS prev` still
    works. On `stopped`, everything is cleared.
- **Progress window:** a non-focusable float anchored bottom-right, just above the statusline,
  e.g. `▶ 34/210 ━━━━━━──── ~6m · af_heart 1.0x`. `status()` returns the same string, or `""`
  when nothing is reading.
- **Voice and speed:** `:TTS voice` and `:TTS speed` apply now and to later `:TTS` in the same
  session. Tab completion asks the core for the voice list once.
- **Requirements:** Neovim ≥ 0.10 (`vim.fn.getregion`, `vim.system`). No default keymaps; the
  README suggests some.

---

## Latency budget (the 10-second promise)

Measured in the spike (Ryzen 9 9950X3D, int8 model; full tables in `spike/RESULTS.md`):

| Step | Cold (CLI, or first `:TTS`) | Warm (Neovim, core running) |
|---|---|---|
| `uv run` with an already-synced env + Python start | 0.01 s | — |
| Import numpy + onnxruntime + kokoro-onnx | 0.1 s | — |
| Load the Kokoro model | 0.3 s | — |
| Render the first sentence (73 / 250 chars) | 0.65 / 1.6 s | same |
| Open the audio device | 0.02 s | — |
| **Total to first sound** | **1.1–2.1 s** (2.9 s at 2 threads, long sentence) | **0.7–1.6 s** |

The one-time model download is excluded and announced while it happens. Sustained rendering is
6.8–9.5× real time at 2–4 threads (4.3× on a single thread), and no playback stalls occurred with
the 3-segment look-ahead.

Startup time is mostly the length of the first segment. If weak hardware ever comes close to the
budget, the fix is a different chunking for the *first* segment only, e.g. cutting it at its first
comma. Only do that if users report
slow starts.

## Testing

- **text.py:** table-driven tests (markdown in → spans + speech out). Most bugs will live here, and
  pure functions make them cheap to pin down.
- **player.py:** `FakeEngine` + `NullAudio` cover pause, seek during render, end of input, and
  voice/speed changes mid-read.
- **rpc.py:** spawn `--rpc --engine fake --audio null`, feed it scripted commands, assert the events.
- **Lua:** `tests/nvim_smoke.lua` drives the real plugin in headless Neovim against the fake core:
  the highlight and progress line, follow, pause, speed, finishing, selections (charwise, and
  linewise from a mapping), completion, and errors. `tests/test_nvim.py` runs it, so `uv run
  pytest` covers everything (it's skipped where `nvim` isn't installed).
- **Lint:** `uv run ruff check` and `uv run ruff format` (ruff is pinned in the dev group, since
  new releases add rules); StyLua for Lua (`.stylua.toml`).
- **CI:** GitHub Actions on ubuntu, macos and windows, all with fake engine/audio. No sound card
  needed.

## Distribution

- **PyPI** `simple-file-tts` (name free as of 2026-10-10). One package installs two commands,
  `simple-file-tts` and `sftts`. Dependencies: `kokoro-onnx`, `miniaudio`, `numpy`, `platformdirs`,
  `truststore` (downloads use the OS's certificates, so corporate proxies work), and `rich` from
  step 2.
  Python `>=3.11,<3.14`: `tomllib` needs 3.11, and kokoro-onnx caps at 3.13. uv picks a matching
  Python automatically.
- **License:** GPL-3.0-or-later. This matches the GPL-3 `phonemizer` and espeak-ng that
  kokoro-onnx pulls in.
- **GPU:** optional extra, `simple-file-tts[gpu]` → `kokoro-onnx[gpu]`. CPU is the default and
  is enough for real time.
- **Neovim:** the same repo, installed by any plugin manager. The Lua code and the Python code
  release together under one tag.

## Not in v1 (several are easy later)

- `--output file.wav` export (small; the engine already produces arrays)
- Piper as a second, lighter engine for low-end machines or more languages
- Remembering where you stopped in a file
- Word-level highlighting
- Multiple input files
- EPUB/PDF input
- Japanese/Chinese voices (need extra text-to-phoneme packages)
- Following input as it grows (`tail -f`)

## Decisions made

| Decision | Choice | Why |
|---|---|---|
| Default model | int8 (92 MB) | Default voice scores the same as fp32 (UTMOS 4.47 vs 4.49); faster on few cores |
| Audio library | miniaudio | sounddevice/PortAudio hung on a common ALSA setup and needs a system package; miniaudio needed nothing |
| License | GPL-3.0-or-later | Matches the GPL-3 text-to-phoneme dependencies |
| Commands | `simple-file-tts` + `sftts` | Long name is self-explanatory, short one for typing |

## Risks

1. **Weak hardware.** Only simulated so far (2 threads on fast cores). Fallbacks, in order:
   a shorter first segment, then Piper as a second engine. Ask early users on old laptops or
   a Raspberry Pi to run `spike/bench.py`.
2. **miniaudio on Linux ARM.** There's no prebuilt wheel, so pip compiles it, which needs a C
   compiler. If ARM users hit this, the fallback is a sounddevice audio class that prefers the
   `pipewire`/`pulse` devices, behind the same small interface.
3. **Other voices with int8** lose about 0.1–0.15 predicted MOS. If users choosing those voices
   notice, `model = "full"` is one line of config.

## Build plan

0. ~~**Spike**~~ Done 2026-10-10. See `spike/RESULTS.md`.
1. ~~**Core:**~~ Done 2026-10-13. `text.py`, `config.py`, `engine.py` (with download), `player.py`,
   `audio.py`, and headless `sftts FILE` / stdin, which prints each segment as it starts.
   52 tests run with the fake engine and silent audio.
2. ~~**TUI:**~~ Done 2026-10-13. Screen, keys, `/dev/tty` and `msvcrt` input, `--check`. Verified in a
   real pseudo-terminal at 70 and 40 columns with the real voice: pause, ↓, speed, 0–9, q, keys
   while stdin is piped, and Ctrl-C (exit 130, terminal mode restored). The Windows key path is
   written but not yet run; CI in step 4 covers it.
3. ~~**Neovim:**~~ Done 2026-10-14. `rpc.py`, the Lua client, highlighting, float, `status()`,
   `:checkhealth`. Verified in real Neovim (in a pseudo-terminal) with the real voice and the
   default `uv run` command: first sound 0.79 s after the first `:TTS` (core start included),
   the highlight on the exact sentence, the cursor following it, the float just above the
   statusline, pause/resume/stop, and `:checkhealth`.
4. **Release:** README (the draft above), CI matrix, `uv.lock`, PyPI publish, tag v0.1.0.
