-- Custom LSP server configuration.
return {
  {
    "neovim/nvim-lspconfig",
    opts = function(_, opts)
      opts.servers = opts.servers or {}
      opts.servers["*"] = opts.servers["*"] or {}
      opts.servers["*"].keys = opts.servers["*"].keys or {}
      vim.list_extend(opts.servers["*"].keys, {
        { "K", false },
        { "gh", vim.lsp.buf.hover, desc = "Hover documentation" },
      })

      -- Override LazyVim's TOML extra and prevent Mason from re-enabling Taplo.
      opts.servers.taplo = { enabled = false }
      opts.servers.tombi = {}

      -- Use the system clangd and keep LazyVim's extra defaults.
      local clangd = opts.servers.clangd or {}
      clangd.mason = false -- don't auto-install via mason; use clangd from PATH
      clangd.cmd = vim.tbl_filter(function(arg)
        return not arg:match("^%-%-fallback%-style=")
      end, clangd.cmd or { "clangd" })
      table.insert(clangd.cmd, "--fallback-style=Google")
      opts.servers.clangd = clangd
    end,
  },

  -- rustaceanvim: use clippy for checks.
  -- Merges into the lang.rust extra's default_settings (preserves its on_attach/dap).
  {
    "mrcjkb/rustaceanvim",
    opts = {
      server = {
        default_settings = {
          ["rust-analyzer"] = {
            check = { command = "clippy" },
          },
        },
      },
    },
  },
}
