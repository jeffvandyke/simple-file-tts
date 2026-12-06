# simple-file-tts

Read text and markdown files aloud with a natural voice that runs on your own computer: from the
terminal, or from the cursor in Neovim.

- **Starts quickly:** speech begins in a second or two and keeps well ahead of real time on an
  ordinary CPU. No GPU or cloud account is needed.
- **Local and private:** after a one-time 120 MB download, everything runs offline.
- **Reads markdown sensibly:** it skips code blocks and front matter, says link text instead of
  URLs, drops `#`, `*` and table pipes, and pauses between paragraphs.
- **41 voices** in American and British English, Spanish, French, Hindi, Italian and Brazilian
  Portuguese, from the [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M) model.

## Install

### Terminal

```sh
uv tool install git+https://github.com/jeffvandyke/simple-file-tts   # or: pipx install git+…
```

This installs two commands, `simple-file-tts` and `sftts` for short. It needs Python 3.11 to 3.13,
which [uv](https://docs.astral.sh/uv/) downloads for you if needed. No system packages are needed
on Linux (x86-64), macOS (Apple Silicon, macOS 14 or newer) or Windows. Intel Macs aren't
supported, because the speech runtime (onnxruntime) has no builds for them. On Linux on ARM, pip
builds the audio library from source, which needs a C compiler.

The voice model downloads the first time you use it (one time only). The terminal and Neovim
share it.

### Neovim

Neovim 0.10 or newer, and [uv](https://docs.astral.sh/uv/) on your PATH. With
[lazy.nvim](https://github.com/folke/lazy.nvim):

```lua
{
  "jeffvandyke/simple-file-tts",
  lazy = false, -- it loads itself on first use; this keeps :TTS and :checkhealth available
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

With Neovim 0.12's built-in plugin manager:

```lua
vim.pack.add({ "https://github.com/jeffvandyke/simple-file-tts" })
```

Other plugin managers work the same way. `build` installs the plugin's Python packages ahead of
time. Without it, the first `:TTS` installs them, which takes about a minute. If you don't use
uv, the plugin runs a `simple-file-tts` command from your PATH instead (from `pipx install`, for
example). Run `:checkhealth simple-file-tts` to check the setup.

## Use it in the terminal

```sh
sftts notes.md
cat notes.md | sftts                 # standard input works too, or `-`
sftts --voice bm_george --speed 1.2 README.md
sftts --list-voices
```

The player draws below your prompt and goes away when you quit:

```
notes.md · af_heart · 1.0x

  What came before, dimmed.
▶ The part being read right now, wrapped to the terminal width.
  What comes next, dimmed.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━╸━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━ 34/210 · ~6 min left
space pause · ←/→ skip · ↑/↓ paragraph · 0–9 jump · +/- speed · q quit
```

| Key | Does |
|---|---|
| space | Pause / resume |
| ← / → (or h / l) | Back / forward one part |
| ↑ / ↓ (or k / j) | Start of this or the previous paragraph / the next paragraph |
| 0–9 | Jump to 0%, 10%, … 90% |
| + / - | Faster / slower |
| q or Esc | Quit |

With `-q`, or when the output isn't a terminal, it just plays, with no screen.

## Use it in Neovim

| Command | Does |
|---|---|
| `:TTS` | Read from the cursor to the end of the buffer; from visual mode, just the selection |
| `:TTS pause` | Pause / resume |
| `:TTS stop` | Stop |
| `:TTS next` / `:TTS prev` | Skip forward / back |
| `:TTS voice <name>` | Change the voice (Tab completes) |
| `:TTS speed <n>` | Change the speed, from 0.5 to 2.0 |

The part being read is highlighted, and the cursor follows it. A small window in the bottom-right
corner shows progress:

```
▶ 34/210 ━━━━━━──── ~6m · af_heart 1.0x
```

A charwise selection reads exactly what's selected; linewise and block selections read whole lines.
The highlight follows the text if you edit while listening, but the voice reads the text as it
was when you started. Run `:TTS` again to pick up edits.

### Keymaps

The plugin sets no keymaps. The ones in the lazy.nvim example above work like a media player's
buttons under `<leader>m`. As of October 2026, LazyVim, kickstart.nvim, NvChad and AstroNvim leave
those keys free by default. `:map <leader>m` shows whether your own config uses them, and any
other free letter works just as well. Without lazy.nvim:

```lua
vim.keymap.set({ "n", "x" }, "<leader>mm", "<cmd>TTS<cr>", { desc = "Read aloud" })
vim.keymap.set("n", "<leader>mp", "<cmd>TTS pause<cr>", { desc = "Pause/resume reading" })
vim.keymap.set("n", "<leader>ms", "<cmd>TTS stop<cr>", { desc = "Stop reading" })
vim.keymap.set("n", "<leader>mn", "<cmd>TTS next<cr>", { desc = "Read the next part" })
vim.keymap.set("n", "<leader>mN", "<cmd>TTS prev<cr>", { desc = "Read the previous part" })
```

The subcommands are also Lua functions: `require("simple-file-tts").read`, `.pause`, `.stop`,
`.next`, `.prev`, `.voice(name)` and `.speed(n)`.

### Options

All are optional; these are the defaults.

```lua
require("simple-file-tts").setup({
  voice = nil,    -- nil: the config file's voice, else af_heart
  speed = nil,    -- nil: the config file's speed, else 1.0
  follow = true,  -- move the cursor along with the reading (in normal mode)
  float = true,   -- show the progress window
  cmd = nil,      -- how to run simple-file-tts, e.g. { "simple-file-tts" }; nil finds it
})
```

For your statusline, `require("simple-file-tts").status()` returns the progress line, or `""`
when nothing is being read. The highlight group is `SimpleFileTtsCurrent`, linked to `Visual`.

## Configuration

One file sets the defaults for both the terminal and Neovim. `sftts --check` shows where it is
(`~/.config/simple-file-tts/config.toml` on Linux):

```toml
voice = "af_heart"
speed = 1.0
model = "small"    # or "full": 326 MB instead of 92 MB, slightly better for some voices
```

Command-line flags and Neovim options override the file.

## Voices

`sftts --list-voices` lists them all. The first letter is the language and the second is the
voice's gender, e.g. `af_heart` is American English, female. Some to try:

- American English: `af_heart` (the default), `af_bella`, `af_nicole`, `am_michael`, `am_fenrir`
- British English: `bf_emma`, `bf_isabella`, `bm_george`, `bm_fable`
- Others: `ef_dora` (Spanish), `ff_siwis` (French), `hf_alpha` (Hindi), `if_sara` (Italian),
  `pf_dora` (Brazilian Portuguese)

## Troubleshooting

`sftts --check` (or `:checkhealth simple-file-tts` in Neovim) checks each part of the setup: the
config file, sound output, model files, the voice, and how fast speech renders on your computer.
For each problem it shows how to fix it. If something still doesn't work, please
[open an issue](https://github.com/jeffvandyke/simple-file-tts/issues) and include that output.

Downloads use your operating system's certificates, so they work behind most corporate proxies.

## How it works

One Python program does all the work. It splits the text into short parts (today, sentences)
and renders a few parts ahead with Kokoro on [onnxruntime](https://onnxruntime.ai/), while
[miniaudio](https://github.com/irmen/pyminiaudio) plays the current one. The terminal player and
the Neovim plugin are thin layers over it. The plugin talks to it in JSON lines, so other editors
could too. [ARCHITECTURE.md](ARCHITECTURE.md) has the details and the measurements behind them.

## Development

```sh
uv sync
uv run pytest            # includes a headless Neovim test when nvim is installed
uv run ruff check && uv run ruff format --check
stylua --check lua plugin tests
```

The tests use a silent fake voice (`--engine fake --audio null`), so they need no model or sound
card.

## License

GPL-3.0-or-later. The voice model is [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M)
(Apache-2.0), run through [kokoro-onnx](https://github.com/thewh1teagle/kokoro-onnx) (MIT), which
uses [eSpeak NG](https://github.com/espeak-ng/espeak-ng) (GPL-3.0) to turn text into phonemes.
