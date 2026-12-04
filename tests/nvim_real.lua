-- The Neovim plugin with the real voice, set up the way a new user gets it: the plugin's own
-- default command (uv runs this checkout), an empty model cache, nothing installed. CI runs it as
--   nvim --headless --clean -l tests/nvim_real.lua
-- on a fresh machine, so the first :TTS creates the environment and downloads the model.
-- Only the audio differs: CI has no sound card, so the core gets --audio null.
local root = vim.fn.fnamemodify(debug.getinfo(1, "S").source:sub(2), ":p:h:h")
vim.opt.rtp:prepend(root)
vim.cmd.runtime("plugin/simple-file-tts.lua")

local function check(ok, what, got)
  if not ok then
    error(what .. (got ~= nil and (": got " .. vim.inspect(got)) or ""), 2)
  end
end

local notes = {}
vim.notify = function(text)
  table.insert(notes, text)
end

-- The default command, before setup() can change it, plus the silent audio.
local cmd = require("simple-file-tts.client").command("--audio")
check(cmd and cmd[1] == "uv", "the default command runs uv", cmd)
table.insert(cmd, "null")

local tts = require("simple-file-tts")
tts.setup({ cmd = cmd })

vim.api.nvim_buf_set_lines(0, 0, -1, false, { "# Hello", "", "This is the real voice. It reads aloud." })
vim.api.nvim_win_set_cursor(0, { 1, 0 })
vim.cmd("TTS")

-- The first run installs everything and downloads the model, which can take minutes.
local started = vim.wait(600000, function()
  return #notes > 0 or vim.startswith(tts.status(), "▶")
end, 100)
check(#notes == 0, "no errors while starting", notes)
check(started, "timed out waiting for the voice to start")

local finished = vim.wait(120000, function()
  return #notes > 0 or tts.status() == ""
end, 100)
check(#notes == 0, "no errors while reading", notes)
check(finished, "timed out waiting for the end", tts.status())

print("real voice read the buffer through the plugin")
