-- Runs the Python core (`simple-file-tts --rpc`) and talks to it in JSON lines.
local M = {
  cmd = nil, -- how to run simple-file-tts, e.g. { "simple-file-tts" }; set by setup()
}

local job, partial, on_event = nil, "", nil
local stderr = {} -- the core's last lines of stderr, shown if it exits with an error

-- The plugin's own directory, which is also the Python project.
local root = vim.fn.fnamemodify(debug.getinfo(1, "S").source:sub(2), ":p:h:h:h")

--- How to run the core with `arg` (e.g. "--rpc"), or nil and why not.
--- `M.cmd` wins; else uv runs this checkout, so the Lua and Python always match;
--- else an installed `simple-file-tts`.
function M.command(arg)
  if M.cmd then
    return vim.list_extend(vim.deepcopy(M.cmd), { arg })
  elseif vim.fn.executable("uv") == 1 then
    return { "uv", "run", "--frozen", "--project", root, "simple-file-tts", arg }
  elseif vim.fn.executable("simple-file-tts") == 1 then
    return { "simple-file-tts", arg }
  end
  return nil, "simple-file-tts needs uv (https://docs.astral.sh/uv/) or the simple-file-tts command on PATH"
end

local function receive(_, data)
  data[1] = partial .. data[1]
  partial = table.remove(data) -- the last item is an unfinished line ("" if none)
  for _, line in ipairs(data) do
    local ok, event = pcall(vim.json.decode, line)
    if ok and type(event) == "table" then
      on_event(event)
    elseif line ~= "" then
      table.insert(stderr, line) -- not ours; keep it for the error report
    end
  end
end

local function keep_stderr(_, data)
  for _, line in ipairs(data) do
    if line ~= "" then
      table.insert(stderr, line)
    end
  end
  while #stderr > 20 do
    table.remove(stderr, 1)
  end
end

--- Start the core unless it's running. `handler(event)` gets every event.
function M.start(handler)
  if job then
    return true
  end
  local command, err = M.command("--rpc")
  if not command then
    return false, err
  end
  on_event, partial, stderr = handler, "", {}
  local ok, id = pcall(vim.fn.jobstart, command, {
    on_stdout = receive,
    on_stderr = keep_stderr,
    on_exit = function(_, code)
      job = nil
      if code ~= 0 and code ~= 143 then -- 143: we stopped it
        local details = #stderr > 0 and ":\n" .. table.concat(stderr, "\n") or ""
        handler({ event = "error", text = "simple-file-tts stopped (exit code " .. code .. ")" .. details })
      end
      handler({ event = "stopped" })
    end,
  })
  if not ok or id <= 0 then
    return false, "couldn't run " .. table.concat(command, " ")
  end
  job = id
  return true
end

function M.running()
  return job ~= nil
end

function M.send(message)
  if job then
    vim.fn.chansend(job, vim.json.encode(message) .. "\n")
  end
end

return M
