import type { Keyboard } from "@raycast/api";
export const config = {
  remoteDebounceMs: 200,
  recentDelayMs: 400,
  pageSize: 30,
  snippetLength: 90,
  defaultSearchMode: "hybrid" as const,
  modeShortcut: {
    modifiers: ["cmd", "shift"],
    key: "m",
  } satisfies Keyboard.Shortcut,
  previewShortcut: {
    modifiers: ["cmd", "shift"],
    key: "p",
  } satisfies Keyboard.Shortcut,
  archiveShortcut: {
    modifiers: ["cmd", "shift"],
    key: "o",
  } satisfies Keyboard.Shortcut,
};
