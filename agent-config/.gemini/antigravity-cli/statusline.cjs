// Keep upstream's Classic preset and fitting; override only glyphs and permission.
const fs = require("node:fs");
const path = require("node:path");
const home = require("node:os").homedir();
let data;
try { data = JSON.parse(fs.readFileSync(0, "utf8")); } catch { process.exit(0); }
if (!data || typeof data !== "object" || Array.isArray(data)) process.exit(0);

function permission() {
  if (data.tool_confirmation_pending === true) return "待批准";
  if (data.cycle_mode && data.cycle_mode !== "default") return data.cycle_mode;
  try {
    const settings = JSON.parse(fs.readFileSync(process.argv[2] ||
      path.join(home, ".gemini/antigravity-cli/settings.json"), "utf8"));
    if (settings.toolPermission === "always-proceed") return "默认 YOLO";
    if (settings.toolPermission === "strict") return "默认 STRICT";
  } catch { /* No local default available. */ }
  return "";
}

const icons = {model: "", mode: "", context: "", contextPct: "", git: "",
  fiveHourBar: "", fiveHourPct: "", weeklyBar: "", weeklyPct: "",
  fiveHourReset: "", weeklyReset: ""};
const label = permission();
const width = data.terminal_width > 0 ? data.terminal_width : Infinity;
// The first callback can precede account/model discovery by several seconds.
if (!data.model?.display_name && !data.model?.id && !data.conversation_id &&
    !data.tool_confirmation_pending && !Object.keys(data.quota || {}).length && width >= 32 &&
    ["", "plan", "auto", "accept-edits", "默认 STRICT", "默认 YOLO"].includes(label)) {
  process.stdout.write(" 模型加载中" + (label ? " |  " + label : "") + "\n");
  return;
}

const lib = path.join(home, ".local/share/agy-renderer/node_modules/agy-powerline/src/lib");
const { defaultConfig, renderStatusline } = require(path.join(lib, "shared.js"));
const { visibleWidth } = require(path.join(lib, "formatters.js"));
const compact = width < 68;
const mode = {id: "mode", icon: icons.mode};
const widgets = defaultConfig().widgets.flatMap(widget => {
  let id = widget.id;
  if (id === "separator") return []; // Classic separates adjacent widgets with its pipe.
  // Two unlabeled percentages are ambiguous. Show the limiting window instead.
  if (width < 34 && id === "fiveHourBar") return [{id: "quota", icon: icons.fiveHourPct}];
  if (width < 34 && id === "weeklyBar") return [];
  if (id === "git" && width < 90) return [];
  if (compact) {
    if (id.endsWith("Reset")) return [];
    if (id === "context") id = "contextPct";
    if (id === "fiveHourBar") id = "fiveHourPct";
    if (id === "weeklyBar") id = "weeklyPct";
  }
  const item = {...widget, id, icon: icons[id]};
  if (id === "contextPct") item.label = "";
  if (id === "model") {
    item.short = compact;
    return label ? [item, mode] : [item];
  }
  return [item];
});
const config = {layout: "classic", theme: "dark-neon", color: "truecolor", widgets};
const display = {...data, cycle_mode: label};
let output = renderStatusline(display, config);
if (label && !output.split("\n", 1)[0].includes(label)) {
  const tail = widgets.slice(widgets.findIndex(w => w.id === "lineBreak"));
  // A short model and a permission can still fit after context is removed.
  for (const header of [[{id: "model", short: true}, mode], [mode, {id: "contextPct", raw: true}], [mode]]) {
    const fitted = header.map(widget => ({...widget, icon: icons[widget.id]}));
    output = renderStatusline(display, {...config, widgets: [...fitted, ...tail]});
    if (output.split("\n", 1)[0].includes(label)) break;
  }
}
// Collapse only if both rendered rows actually fit, including wide glyphs.
const rows = output.split("\n");
if (rows.length === 2 && Number.isFinite(width)) {
  const joined = rows.join(" \x1b[2m|\x1b[0m ");
  if (visibleWidth(joined) <= width) output = joined;
}
process.stdout.write(output + "\n");
