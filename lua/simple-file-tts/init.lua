-- simple-file-tts for Neovim: `:TTS` reads aloud from the cursor, or just the selection.
-- The Python core does the work; this file sends it the text and draws what it reports.
local client = require("simple-file-tts.client")

local M = {}

local PROTOCOL = 1
local MARKERS = { playing = "▶", paused = "‖", buffering = "…" }

local config = {
  voice = nil, -- nil: the config file's voice, or af_heart
  speed = nil, -- nil: the config file's speed, or 1.0
  follow = true, -- move the cursor along with the reading (normal mode only)
  float = true, -- show progress in a small window in the bottom-right corner
  cmd = nil, -- how to run simple-file-tts; nil: this plugin's own copy through uv, else PATH
}

local ns = vim.api.nvim_create_namespace("simple-file-tts")

-- What's being read: the buffer, one extmark per segment, the highlight's extmark, the latest
-- "playing" event and the state shown by the status marker.
local reading = { marks = {} }
local pending_buf -- the buffer of the last `load`, until the core answers it
local voices -- for completion, once the core has listed them
local ready, echoed = false, false
local float = {}

local function notify(text, level)
  vim.notify("simple-file-tts: " .. text, level or vim.log.levels.ERROR)
end

local function echo(text) -- a passing message that isn't kept in :messages
  vim.api.nvim_echo({ { "simple-file-tts: " .. text } }, false, {})
  echoed = true
end

local function clear_echo()
  if echoed then
    vim.api.nvim_echo({ { "" } }, false, {})
    echoed = false
  end
end

--- The progress line, e.g. "▶ 34/210 ━━━━────── ~6m · af_heart 1.0x", or "" when not reading.
function M.status()
  local now = reading.now
  if not (now and reading.state) then
    return ""
  end
  local done = math.floor(10 * (now.index + 1) / now.total + 0.5)
  local left = now.left >= 60 and ("~%dm"):format(math.floor(now.left / 60))
    or ("~%ds"):format(math.max(1, now.left))
  return ("%s %d/%d %s%s %s · %s %.1fx"):format(
    MARKERS[reading.state],
    now.index + 1,
    now.total,
    ("━"):rep(done),
    ("─"):rep(10 - done),
    left,
    now.voice,
    now.speed
  )
end

local function show_float(text)
  local opts = {
    relative = "editor",
    anchor = "SE",
    row = vim.o.lines - vim.o.cmdheight - 1,
    col = vim.o.columns,
    width = vim.fn.strdisplaywidth(text),
    height = 1,
    style = "minimal",
    focusable = false,
    zindex = 50,
  }
  if not (float.buf and vim.api.nvim_buf_is_valid(float.buf)) then
    float.buf = vim.api.nvim_create_buf(false, true)
  end
  vim.api.nvim_buf_set_lines(float.buf, 0, -1, false, { text })
  if float.win and vim.api.nvim_win_is_valid(float.win) then
    vim.api.nvim_win_set_config(float.win, opts)
  else
    opts.noautocmd = true
    float.win = vim.api.nvim_open_win(float.buf, false, opts)
  end
end

local function redraw()
  local text = M.status()
  if config.float and text ~= "" then
    show_float(text)
  elseif float.win and vim.api.nvim_win_is_valid(float.win) then
    vim.api.nvim_win_close(float.win, true)
  end
  vim.cmd.redrawstatus()
end

-- What to do with each event from the core.
local handlers = {}

function handlers.ready(event)
  ready = true
  clear_echo()
  if event.protocol ~= PROTOCOL then
    notify(("the core (version %s) doesn't match this plugin; update both"):format(event.version))
  end
end

function handlers.status(event)
  echo(event.text)
end

function handlers.loaded(event)
  clear_echo()
  local buf = pending_buf
  if not (buf and vim.api.nvim_buf_is_valid(buf)) then
    return client.send({ cmd = "stop" })
  end
  reading = { buf = buf, marks = {}, state = "buffering" }
  for i, r in ipairs(event.ranges) do
    reading.marks[i] = vim.api.nvim_buf_set_extmark(buf, ns, r[1], r[2], {
      end_row = r[3],
      end_col = r[4],
      strict = false, -- the buffer may have changed since the text was sent
    })
  end
end

function handlers.playing(event)
  if not (reading.buf and vim.api.nvim_buf_is_valid(reading.buf)) then
    return client.send({ cmd = "stop" })
  end
  reading.now, reading.state = event, "playing"
  -- The segment's extmark has moved with any edits, so highlight where it is now.
  local mark = vim.api.nvim_buf_get_extmark_by_id(reading.buf, ns, reading.marks[event.index + 1], {
    details = true,
  })
  if #mark > 0 then
    local row, col, details = mark[1], mark[2], mark[3]
    reading.hl = vim.api.nvim_buf_set_extmark(reading.buf, ns, row, col, {
      id = reading.hl,
      end_row = details.end_row,
      end_col = details.end_col,
      hl_group = "SimpleFileTtsCurrent",
    })
    local here = vim.api.nvim_get_current_buf() == reading.buf and vim.api.nvim_get_mode().mode == "n"
    if config.follow and here then
      vim.api.nvim_win_set_cursor(0, { row + 1, col })
    end
  end
  redraw()
end

for event, state in pairs({ buffering = "buffering", paused = "paused", resumed = "playing" }) do
  handlers[event] = function()
    reading.state = state
    redraw()
  end
end

function handlers.finished() -- the marks stay, so :TTS prev can go back
  if reading.hl and vim.api.nvim_buf_is_valid(reading.buf) then
    vim.api.nvim_buf_del_extmark(reading.buf, ns, reading.hl)
  end
  reading.hl, reading.state = nil, nil
  redraw()
end

function handlers.stopped()
  if reading.buf and vim.api.nvim_buf_is_valid(reading.buf) then
    vim.api.nvim_buf_clear_namespace(reading.buf, ns, 0, -1)
  end
  reading = { marks = {} }
  redraw()
end

function handlers.voices(event)
  voices = event.voices
end

function handlers.error(event)
  notify(event.text)
end

local function start()
  if client.running() then
    return true
  end
  ready = false
  local ok, err = client.start(function(event)
    local handler = handlers[event.event]
    if handler then
      handler(event)
    end
  end)
  if not ok then
    notify(err)
    return false
  end
  vim.defer_fn(function()
    if client.running() and not ready then
      echo("starting… (the first start installs its Python packages)")
    end
  end, 3000)
  return true
end

-- The visual selection or command range as { lines, offset }, or nil to read from the cursor.
local function selection(opts)
  local mode, kind, first, last = vim.fn.mode(), nil, nil, nil
  if mode == "v" or mode == "V" or mode == "\22" then -- from a visual-mode mapping
    kind, first, last = mode, vim.fn.getpos("v"), vim.fn.getpos(".")
    vim.cmd.normal({ vim.keycode("<Esc>"), bang = true })
  elseif opts.range and opts.range > 0 then
    if opts.line1 == vim.fn.line("'<") and opts.line2 == vim.fn.line("'>") then -- :'<,'>TTS
      kind, first, last = vim.fn.visualmode(), vim.fn.getpos("'<"), vim.fn.getpos("'>")
    else -- a plain line range, e.g. :3,8TTS
      kind, first, last = "V", { 0, opts.line1, 1, 0 }, { 0, opts.line2, 1, 0 }
    end
  else
    return nil
  end
  if first[2] > last[2] or (first[2] == last[2] and first[3] > last[3]) then
    first, last = last, first
  end
  if kind == "v" then
    return { lines = vim.fn.getregion(first, last, { type = "v" }), offset = { first[2] - 1, first[3] - 1 } }
  end
  -- Linewise, and also block selections: those read the whole lines they cover.
  return { lines = vim.api.nvim_buf_get_lines(0, first[2] - 1, last[2], false), offset = { first[2] - 1, 0 } }
end

--- Read from the cursor to the end of the buffer, or just the selection (in visual mode, or with
--- a range from :TTS). Replaces whatever is being read.
function M.read(opts)
  local sel = selection(opts or {})
  local message = { cmd = "load", voice = config.voice, speed = config.speed }
  if sel then
    message.text, message.offset = table.concat(sel.lines, "\n"), sel.offset
  else
    local cursor = vim.api.nvim_win_get_cursor(0)
    message.text = table.concat(vim.api.nvim_buf_get_lines(0, 0, -1, false), "\n")
    message.cursor = { cursor[1] - 1, cursor[2] }
  end
  if start() then
    pending_buf = vim.api.nvim_get_current_buf()
    client.send(message)
  end
end

function M.pause() -- or resume
  client.send({ cmd = "pause" })
end

function M.stop()
  client.send({ cmd = "stop" })
end

function M.next()
  client.send({ cmd = "skip", by = 1 })
end

function M.prev()
  client.send({ cmd = "skip", by = -1 })
end

--- Change the voice, now and for the rest of the session.
function M.voice(name)
  if not name then
    return notify("which voice? e.g. :TTS voice af_heart (Tab lists them)")
  end
  config.voice = name
  client.send({ cmd = "set", voice = name })
end

--- Change the speed (0.5 to 2.0), now and for the rest of the session.
function M.speed(value)
  local speed = tonumber(value)
  if not speed then
    return notify("speed must be a number, e.g. :TTS speed 1.2")
  end
  config.speed = speed
  client.send({ cmd = "set", speed = speed })
end

--- Voice names, asking the core for them the first time (it starts if needed).
function M.voices()
  if not voices and start() then
    client.send({ cmd = "voices" })
    vim.wait(3000, function()
      return voices ~= nil
    end, 20)
  end
  return voices or {}
end

local subcommands = { "pause", "stop", "next", "prev", "voice", "speed" }

--- The :TTS command.
function M.command(opts)
  local name, arg = opts.fargs[1], opts.fargs[2]
  if not name then
    return M.read(opts)
  end
  if not vim.tbl_contains(subcommands, name) then
    return notify(("unknown :TTS %s; try one of: %s"):format(name, table.concat(subcommands, ", ")))
  end
  M[name](arg)
end

function M.complete(arglead, cmdline)
  local words = vim.split(vim.trim(cmdline) .. (cmdline:match("%s$") and " " or ""), "%s+")
  local choices = #words == 2 and subcommands or (#words == 3 and words[2] == "voice" and M.voices()) or {}
  return vim.tbl_filter(function(choice)
    return vim.startswith(choice, arglead)
  end, choices)
end

function M.setup(opts)
  config = vim.tbl_extend("force", config, opts or {})
  client.cmd = config.cmd
end

return M
