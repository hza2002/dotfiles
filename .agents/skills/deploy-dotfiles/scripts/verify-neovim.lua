local api = vim.api
local workspace = vim.env.DOTFILES_NVIM_DEPLOY_DIR
local stage = vim.env.DOTFILES_NVIM_DEPLOY_STAGE
local config_path = vim.fn.stdpath("config")
local pins_path = config_path .. "/lazy-lock.json"
local pins_lines = vim.fn.readfile(pins_path, "b")
local pins = vim.json.decode(table.concat(pins_lines, "\n"))
assert(type(pins) == "table" and pins["lazy.nvim"], "Missing lazy.nvim pin in " .. pins_path)
local original_lock = workspace .. "/original-lock.json"
if stage == "install" then
  assert(vim.fn.writefile(pins_lines, original_lock, "b") == 0, "Could not record the original Neovim pins")
else
  assert(vim.deep_equal(pins_lines, vim.fn.readfile(original_lock, "b")), "Neovim lockfile changed during deployment")
end
local scratch_lock = workspace .. "/lazy-lock.json"
assert(vim.fn.writefile(pins_lines, scratch_lock, "b") == 0, "Could not copy Neovim lockfile")
vim.g.dotfiles_deploy_lockfile = scratch_lock
local lazyvim_path = config_path .. "/lazyvim.json"
if vim.uv.fs_stat(lazyvim_path) then
  local scratch_lazyvim = workspace .. "/lazyvim.json"
  assert(vim.fn.writefile(vim.fn.readfile(lazyvim_path, "b"), scratch_lazyvim, "b") == 0, "Could not copy lazyvim.json")
  vim.g.lazyvim_json = scratch_lazyvim
end

local function wait_for(description, ready, pending)
  if not vim.wait(300000, ready, 100) then
    error("Timed out waiting for " .. description .. (pending and ": " .. pending() or ""))
  end
end

local function task_errors(plugins)
  for name, plugin in pairs(plugins) do
    for _, task in ipairs(plugin._.tasks or {}) do
      if task:has_errors() then
        local message = vim.trim(task:output(vim.log.levels.ERROR))
        error(name .. " " .. task.name .. " failed: " .. (message ~= "" and message or "see lazy.nvim output"))
      end
    end
  end
end

local function built(plugin)
  return vim.iter(plugin._.tasks or {}):any(function(task)
    return task.name == "build" and not task:running() and not task:has_errors()
  end)
end

local function verify_mason()
  if not LazyVim.has("mason.nvim") then
    return
  end
  require("lazy").load({ plugins = { "mason.nvim" } })
  local registry = require("mason-registry")
  local result
  registry.refresh(function(ok)
    result = ok
  end)
  wait_for("Mason registry", function()
    return result ~= nil
  end)
  assert(result, "Mason registry refresh failed")
  if LazyVim.has("mason-lspconfig.nvim") then
    require("lazy").load({ plugins = { "nvim-lspconfig" } })
  end

  local Package = require("mason-core.package")
  local required = {}
  for _, item in ipairs(LazyVim.opts("mason.nvim").ensure_installed or {}) do
    local name, version = Package.Parse(item)
    required[name] = version or true
  end
  if LazyVim.has("mason-lspconfig.nvim") then
    local mappings = require("mason-lspconfig").get_mappings().lspconfig_to_package
    for _, item in ipairs(require("mason-lspconfig.settings").current.ensure_installed) do
      local server, version = Package.Parse(item)
      local name = assert(mappings[server], "No Mason package for " .. server)
      required[name] = version or required[name] or true
    end
  end
  local packages = {}
  for name, version in pairs(required) do
    local package = registry.get_package(name)
    packages[name] = package
    local installed = package:get_installed_version()
    if (not installed or (version ~= true and installed ~= version)) and not package:is_installing() then
      package:install({ version = type(version) == "string" and version or nil, force = package:is_installed() })
    end
  end
  wait_for("Mason installations", function()
    for _, package in pairs(packages) do
      if package:is_installing() then
        return false
      end
    end
    return true
  end)
  local bin = require("mason.settings").current.install_root_dir .. "/bin/"
  for name, package in pairs(packages) do
    local version = package:get_installed_version()
    assert(version, "Mason package has no installation receipt: " .. name)
    assert(required[name] == true or required[name] == version, "Mason package version mismatch: " .. name)
    local receipt = assert(package:get_receipt():or_else(nil), "Could not read Mason receipt: " .. name)
    for executable in pairs(receipt:get_links().bin) do
      assert(vim.fn.executable(bin .. executable) == 1, "Mason executable is unavailable: " .. bin .. executable)
    end
  end
end

local function verify_treesitter()
  if not LazyVim.has("nvim-treesitter") then
    return
  end
  require("lazy").load({ plugins = { "nvim-treesitter" } })
  local langs = LazyVim.opts("nvim-treesitter").ensure_installed or {}
  local missing
  wait_for("Tree-sitter parsers", function()
    local installed = require("nvim-treesitter").get_installed("parsers")
    missing = vim.tbl_filter(function(lang)
      return not vim.tbl_contains(installed, vim.treesitter.language.get_lang(lang))
    end, langs)
    return #missing == 0
  end, function()
    return table.concat(missing, ", ")
  end)
  for _, lang in ipairs(langs) do
    assert(vim.treesitter.language.add(vim.treesitter.language.get_lang(lang)), "Could not load parser " .. lang)
  end
end

local function verify()
  local lazy = require("lazy")
  local config = require("lazy.core.config")
  assert(
    config.options.lockfile == scratch_lock,
    "The linked Neovim configuration did not select the temporary lockfile"
  )
  task_errors(config.plugins)
  if stage == "install" then
    local completed = {}
    for name, plugin in pairs(config.plugins) do
      if built(plugin) then
        completed[#completed + 1] = name
      end
    end
    assert(vim.fn.writefile(completed, workspace .. "/builds") == 0, "Could not record Neovim builds")
    return
  end
  local completed = vim.fn.readfile(workspace .. "/builds")
  local git = require("lazy.manage.git")
  local function revision(plugin)
    local info = git.info(plugin.dir)
    return info and info.commit
  end
  local restore = {}
  local unpinned = {}
  for name, plugin in pairs(config.plugins) do
    if not plugin._.is_local then
      local pin = pins[name]
      if not pin then
        unpinned[#unpinned + 1] = name
      elseif revision(plugin) ~= pin.commit then
        restore[#restore + 1] = name
      end
    end
  end
  if #restore > 0 then
    assert(vim.fn.filereadable(workspace .. "/restored") == 0, "Plugin revisions changed again after restore")
    -- Startup can rewrite Lazy's scratch lock and replace the pins Restore would read.
    assert(
      vim.deep_equal(pins_lines, vim.fn.readfile(scratch_lock, "b")),
      "Neovim startup changed the temporary lock again"
    )
    lazy.restore({ plugins = restore, wait = true, show = false })
    task_errors(config.plugins)
    for _, name in ipairs(restore) do
      local plugin = assert(config.plugins[name], "Plugin disappeared after restoring " .. name)
      assert(revision(plugin) == pins[name].commit, "Could not restore " .. name)
      if built(plugin) then
        completed[#completed + 1] = name
      end
    end
    assert(vim.fn.writefile(completed, workspace .. "/builds") == 0, "Could not record Neovim builds")
    assert(vim.fn.writefile({}, workspace .. "/restored") == 0, "Could not record restored revisions")
    return
  end
  table.sort(unpinned)
  assert(#unpinned == 0, "No locked revision for " .. table.concat(unpinned, ", "))
  local builds = {}
  for name, plugin in pairs(config.plugins) do
    local has_builder = plugin.build
      or vim.uv.fs_stat(plugin.dir .. "/build.lua")
      or vim.uv.fs_stat(plugin.dir .. "/build/init.lua")
    -- Rebuild when this run has no successful result, including after a failed prior run.
    if plugin.build ~= false and has_builder and not built(plugin) and not vim.tbl_contains(completed, name) then
      builds[#builds + 1] = name
    end
  end
  if #builds > 0 then
    lazy.build({ plugins = builds, wait = true, show = false })
    task_errors(config.plugins)
  end
  verify_mason()
  verify_treesitter()
  task_errors(config.plugins)
  assert(vim.deep_equal(pins_lines, vim.fn.readfile(pins_path, "b")), "Neovim lockfile changed during deployment")
end

api.nvim_create_autocmd("VimEnter", {
  once = true,
  callback = function()
    local ok, err = xpcall(verify, debug.traceback)
    if not ok then
      api.nvim_err_writeln(err)
      vim.cmd("cquit 1")
      return
    end
    assert(vim.fn.writefile({}, workspace .. "/" .. stage) == 0, "Could not record Neovim verification result")
    vim.cmd("qa")
  end,
})
