-- :checkhealth simple-file-tts, which shows what `simple-file-tts --check` finds.
local M = {}

function M.check()
  local health = vim.health
  health.start("simple-file-tts")
  if vim.fn.has("nvim-0.10") == 1 then
    health.ok("Neovim " .. tostring(vim.version()))
  else
    health.error("Neovim 0.10 or newer is needed")
  end

  local command, err = require("simple-file-tts.client").command("--check")
  if not command then
    return health.error(err)
  end
  health.info("runs: " .. table.concat(command, " "))
  local result = vim.system(command, { text = true }):wait(120000)
  local lines = vim.split(result.stdout or "", "\n", { trimempty = true })
  if #lines == 0 then
    return health.error("it didn't run: " .. vim.trim(result.stderr or ""))
  end
  -- Lines look like "voice     ok       af_heart (...)", a problem's fix on the line after it.
  for i, line in ipairs(lines) do
    local name, verdict, detail = line:match("^(%S+)%s+(%S+)%s+(.*)$")
    local fix = (lines[i + 1] or ""):match("^%s+fix: (.*)$")
    if line:match("^%s+fix:") or name == "keyboard" then -- shown with its problem / only for the terminal
    elseif verdict == "ok" then
      health.ok(name .. ": " .. detail)
    elseif verdict == "PROBLEM" then
      health.error(name .. ": " .. detail, fix and { fix } or nil)
    else
      health.info(line)
    end
  end
end

return M
