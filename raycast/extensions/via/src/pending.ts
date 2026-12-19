// A second shortcut can arrive before React renders the pending state.
// Keep ownership synchronous and give each render an immutable snapshot.
export function createPendingActions(
  update: (pending: ReadonlySet<string>) => void,
) {
  const active = new Set<string>();
  return async (key: string, action: () => Promise<void>) => {
    if (active.has(key)) return;
    active.add(key);
    try {
      update(new Set(active));
      await action();
    } finally {
      active.delete(key);
      update(new Set(active));
    }
  };
}
