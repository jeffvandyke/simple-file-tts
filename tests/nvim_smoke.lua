-- The Neovim plugin against the fake core, in headless Neovim. tests/test_nvim.py runs it as
--   nvim --headless --clean -l tests/nvim_smoke.lua <command that runs simple-file-tts>
-- and it exits non-zero on the first failed check.
local root = vim.fn.fnamemodify(debug.getinfo(1, "S").source:sub(2), ":p:h:h")
vim.opt.rtp:prepend(root)
vim.cmd.runtime("plugin/simple-file-tts.lua")

local tts = require("simple-file-tts")
tts.setup({ cmd = { unpack(_G.arg) }, voice = "af_heart", speed = 1.0 }) -- not your config file
local ns = vim.api.nvim_get_namespaces()["simple-file-tts"]

local notes = {}
vim.notify = function(text)
  table.insert(notes, text)
end

local function check(ok, what, got)
  if not ok then
    error(what .. (got ~= nil and (": got " .. vim.inspect(got)) or ""), 2)
  end
end

local function wait_for(what, condition)
  check(vim.wait(5000, condition, 10), "timed out waiting for " .. what)
end

local function marks()
  return vim.api.nvim_buf_get_extmarks(0, ns, 0, -1, { details = true })
end

local function highlight()
  for _, m in ipairs(marks()) do
    if m[4].hl_group then
      return { m[2], m[3], m[4].end_row, m[4].end_col }
    end
  end
end

local function floats()
  return #vim.tbl_filter(function(w)
    return vim.api.nvim_win_get_config(w).relative ~= ""
  end, vim.api.nvim_list_wins())
end

-- A long sentence plays for a while, even at the fake audio's 50x speed.
local long = "This sentence is long" .. (" and it goes on"):rep(16) .. "."
vim.api.nvim_buf_set_lines(0, 0, -1, false, { "# Café", "", "Über alles. " .. long, "", "Last one." })

-- From the cursor: starts at the segment under it, highlights it, follows it, shows progress.
vim.api.nvim_win_set_cursor(0, { 3, 20 })
vim.cmd("TTS")
wait_for("the highlight", function()
  return highlight() ~= nil
end)
check(vim.deep_equal(highlight(), { 2, 13, 2, 13 + #long }), "highlight on the long sentence", highlight())
check(#marks() == 5, "one mark per segment, plus the highlight", #marks())
check(vim.startswith(tts.status(), "▶ 3/4 ━━━━━━━━── "), "status line", tts.status())
check(tts.status():find("· af_heart 1.0x", 1, true), "voice and speed in the status", tts.status())
check(
  vim.deep_equal(vim.api.nvim_win_get_cursor(0), { 3, 13 }),
  "cursor follows",
  vim.api.nvim_win_get_cursor(0)
)
check(floats() == 1, "progress window open")

vim.cmd("TTS pause")
wait_for("pause", function()
  return vim.startswith(tts.status(), "‖")
end)
vim.cmd("TTS pause")
wait_for("resume", function()
  return vim.startswith(tts.status(), "▶")
end)
vim.cmd("TTS speed 1.5")
wait_for("new speed", function()
  return tts.status():find("1.5x", 1, true)
end)

-- Plays to the end: the highlight and window go, the marks stay for :TTS prev.
wait_for("the end", function()
  return tts.status() == ""
end)
check(highlight() == nil and #marks() == 4 and floats() == 0, "finished", marks())

-- A charwise selection: ranges point into the buffer, not into the selected text.
vim.api.nvim_win_set_cursor(0, { 3, 6 }) -- from "alles." to "Last one" (without its period)
vim.cmd("normal! vjjll")
vim.cmd("normal! \27")
vim.cmd("'<,'>TTS")
wait_for("the selection's segments", function()
  return #marks() >= 3 and marks()[1][2] == 2 -- the old marks are replaced
end)
local m = marks()
check(m[1][2] == 2 and m[1][3] == 6 and m[1][4].end_col == 12, "first segment of the selection", m[1])
check(m[3][2] == 4 and m[3][3] == 0 and m[3][4].end_col == 8, "last segment ends with the selection", m[3])
vim.cmd("TTS stop")
wait_for("stop", function()
  return #marks() == 0 and tts.status() == ""
end)

-- The suggested visual-mode mapping reads the selection: here linewise, selected bottom to top.
vim.keymap.set("x", "R", "<cmd>TTS<cr>")
vim.api.nvim_win_set_cursor(0, { 5, 2 })
vim.api.nvim_feedkeys("VkkR", "xt", false)
check(vim.fn.mode() == "n", "left visual mode", vim.fn.mode())
wait_for("the lines", function()
  local m = marks()
  return #m >= 3 and m[1][2] == 2 and m[1][3] == 0 and m[3][2] == 4 and m[3][4].end_col == 9
end)
vim.cmd("TTS stop")

-- Completion, and errors reported by the core.
check(vim.deep_equal(tts.complete("p", "TTS p"), { "pause", "prev" }), "subcommand completion")
check(vim.deep_equal(tts.complete("", "TTS voice "), { "af_heart", "bm_george" }), "voice completion")
vim.cmd("TTS voice nobody")
wait_for("unknown voice error", function()
  return vim.tbl_contains(notes, "simple-file-tts: unknown voice 'nobody'")
end)
vim.cmd("TTS voice af_heart")
vim.api.nvim_buf_set_lines(0, 0, -1, false, { "```", "code only", "```" })
vim.cmd("TTS")
wait_for("nothing to read", function()
  return vim.tbl_contains(notes, "simple-file-tts: nothing to read")
end)

print("nvim smoke test passed")
