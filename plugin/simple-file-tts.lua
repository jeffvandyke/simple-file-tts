-- Registers :TTS. The rest loads on first use.
if vim.g.loaded_simple_file_tts then
  return
end
vim.g.loaded_simple_file_tts = true

local function define_highlight()
  vim.api.nvim_set_hl(0, "SimpleFileTtsCurrent", { link = "Visual", default = true })
end
define_highlight()
vim.api.nvim_create_autocmd("ColorScheme", { callback = define_highlight })

vim.api.nvim_create_user_command("TTS", function(opts)
  require("simple-file-tts").command(opts)
end, {
  nargs = "*",
  range = true,
  desc = "Read aloud from the cursor or the selection; or pause, stop, next, prev, voice, speed",
  complete = function(arglead, cmdline)
    return require("simple-file-tts").complete(arglead, cmdline)
  end,
})
