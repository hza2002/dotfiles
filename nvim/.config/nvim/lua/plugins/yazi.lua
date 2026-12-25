local use_yazi = not vim.g.vscode
  and vim.fn.executable("yazi") == 1
  and vim.fn.executable("ya") == 1

return {
  {
    "mikavilpas/yazi.nvim",
    cond = use_yazi,
    version = "*",
    -- Load at startup so the netrw hijack is registered before opening a directory.
    lazy = false,
    dependencies = { { "nvim-lua/plenary.nvim", lazy = true } },
    keys = {
      { "<leader>e", "<cmd>Yazi<cr>", mode = { "n", "v" }, desc = "Yazi at current file" },
      { "<leader>E", "<cmd>Yazi cwd<cr>", desc = "Yazi in working directory" },
    },
    ---@type YaziConfig
    opts = {
      open_for_directories = true, -- open yazi instead of netrw on directories
      integrations = {
        grep_in_directory = "fzf-lua", -- match LazyVim's picker (no telescope)
        grep_in_selected_files = "fzf-lua",
      },
    },
    init = function()
      -- yazi.nvim's hijack only kills FileExplorer autocmds, not the netrw plugin itself.
      -- Set this in `init` (pre-plugin-load) so netrw never loads.
      vim.g.loaded_netrwPlugin = 1
    end,
  },

  -- Give Yazi the explorer mappings when available. Keep both plugins' pins
  -- and checkouts when switching between devices or VS Code.
  { "nvim-neo-tree/neo-tree.nvim", cond = not use_yazi and not vim.g.vscode },
}
