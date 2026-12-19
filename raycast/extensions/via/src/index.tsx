import {
  Action,
  ActionPanel,
  Color,
  Icon,
  Keyboard,
  List,
  Toast,
  showToast,
  useNavigation,
} from "@raycast/api";
import { runAppleScript, usePromise } from "@raycast/utils";
import { existsSync } from "node:fs";
import { useEffect, useRef, useState } from "react";
import { createPendingActions } from "./pending";
import type { Choice, Route, Vpn, VpnId } from "./status";
import {
  checkRoute,
  loadRoutes,
  loadVpns,
  openClash,
  selectRoute,
  toggleVpn,
} from "./via";

const routeNames = { use: "Proxy", ai: "AI" };
const vpnNames = { school: "School", work: "Work" };
const vpnStates = {
  connected: { value: "Connected", color: Color.Green },
  disconnected: { value: "Disconnected", color: Color.SecondaryText },
  unhealthy: { value: "Needs Attention", color: Color.Orange },
  not_configured: { value: "Not Set Up", color: Color.SecondaryText },
  disabled: { value: "Disabled", color: Color.SecondaryText },
};

function useActions() {
  const [pending, update] = useState<ReadonlySet<string>>(new Set());
  const [once] = useState(() => createPendingActions(update));
  function run(key: string, title: string, action: () => Promise<unknown>) {
    return once(key, async () => {
      const toast = await showToast({ style: Toast.Style.Animated, title });
      try {
        await action();
        toast.style = Toast.Style.Success;
      } catch (error) {
        toast.style = Toast.Style.Failure;
        toast.message =
          error instanceof Error ? error.message : "Action failed.";
      }
    });
  }
  return { pending, run };
}

// Setup needs a terminal. Keep credentials and shell input out of the extension.
async function setup(id: VpnId) {
  const command =
    id === "school"
      ? 'exec "$HOME/.local/bin/via" school on'
      : 'config="$("$HOME/.local/bin/via" work setup)" && exec nvim "$config"';
  try {
    await runAppleScript(
      `on run argv
        set shellCommand to item 1 of argv
        tell application "Ghostty"
          set surfaceConfig to new surface configuration
          set command of surfaceConfig to shellCommand
          set wait after command of surfaceConfig to false
          set setupWindow to new window with configuration surfaceConfig
          activate window setupWindow
        end tell
      end run`,
      [`/bin/zsh -lc '${command}'`],
    );
  } catch {
    throw new Error(
      "Open Ghostty and run " +
        (id === "school" ? "via school on" : "via work setup") +
        ".",
    );
  }
}

function latency(choice?: Choice) {
  if (!choice?.delayMs) return undefined;
  const when = choice.testedAt
    ? new Date(choice.testedAt).toLocaleTimeString()
    : undefined;
  return {
    text: `${choice.delayMs} ms`,
    tooltip: when && `Last test at ${when}`,
  };
}

export default function Via() {
  const routing = usePromise(loadRoutes);
  const vpnStatus = usePromise(loadVpns);
  const { pending, run } = useActions();
  const routes = routing.data?.data;
  const vpns = vpnStatus.data?.data;
  const tun =
    routes?.tun == null ? undefined : routes.tun ? "TUN on" : "TUN off";
  const refresh = () =>
    run("refresh", "Refresh Via", async () => {
      const [nextRoutes, nextVpns] = await Promise.all([
        routing.revalidate(),
        vpnStatus.revalidate(),
      ]);
      const error = nextRoutes?.error ?? nextVpns?.error;
      if (error) throw new Error(error);
    });
  const utilities = (
    <ActionPanel.Section>
      <Action
        title="Refresh Status"
        icon={Icon.ArrowClockwise}
        shortcut={Keyboard.Shortcut.Common.Refresh}
        onAction={refresh}
      />
      <Action
        title="Open Clash Verge"
        icon={Icon.AppWindow}
        shortcut={Keyboard.Shortcut.Common.Open}
        onAction={() => run("gui", "Open Clash Verge", openClash)}
      />
    </ActionPanel.Section>
  );

  function unavailable(title: string, subtitle: string) {
    return (
      <List.Item
        title={title}
        subtitle={subtitle}
        icon={{ source: Icon.Warning, tintColor: Color.Orange }}
        actions={<ActionPanel>{utilities}</ActionPanel>}
      />
    );
  }

  function connection(vpn: Vpn) {
    const title = vpnNames[vpn.id];
    const { action } = vpn;
    const canSetUp =
      vpn.id === "work" ||
      vpn.issues.some((issue) => issue.code === "missing_credentials");
    const busy = pending.has(vpn.id);
    const elapsed = vpn.processes[0]?.elapsed;
    const subtitle =
      vpn.issues[0]?.message ?? (elapsed ? `Up ${elapsed}` : undefined);
    const label =
      action &&
      `${{ on: "Connect", off: "Disconnect", reconnect: "Reconnect" }[action]} ${title} VPN`;
    return (
      <List.Item
        key={vpn.id}
        title={title}
        subtitle={subtitle}
        keywords={["vpn", vpn.state]}
        icon={vpn.id === "school" ? Icon.Book : Icon.Building}
        accessories={[
          busy ? { text: "Working…" } : { tag: vpnStates[vpn.state] },
        ]}
        actions={
          <ActionPanel>
            {action && label && !busy && (
              <Action
                title={label}
                icon={
                  action === "on"
                    ? Icon.Link
                    : action === "off"
                      ? Icon.XMarkCircle
                      : Icon.ArrowClockwise
                }
                onAction={() =>
                  run(vpn.id, label, () => toggleVpn(vpn, vpnStatus.revalidate))
                }
              />
            )}
            {!busy && canSetUp && (
              <Action
                title={
                  vpn.id === "work"
                    ? "Edit Setup in Ghostty"
                    : "Set up and Connect in Ghostty"
                }
                icon={Icon.Terminal}
                onAction={() =>
                  run(vpn.id, "Open Ghostty", () => setup(vpn.id))
                }
              />
            )}
            {existsSync(vpn.logPath) && (
              <Action.Open
                title="Open Log"
                icon={Icon.Document}
                target={vpn.logPath}
              />
            )}
            {utilities}
          </ActionPanel>
        }
      />
    );
  }

  return (
    <List
      isLoading={routing.isLoading || vpnStatus.isLoading || pending.size > 0}
      searchBarPlaceholder="Search routes and VPNs"
    >
      <List.Section title="Routes" subtitle={tun}>
        {routing.data?.error &&
          unavailable("Routes Unavailable", routing.data.error)}
        {routes?.routes.map((route) => {
          const current = route.choices.find((c) => c.name === route.selected);
          const delay = latency(current);
          const title = routeNames[route.id];
          return (
            <List.Item
              key={route.id}
              title={title}
              icon={{
                source: route.id === "use" ? Icon.Globe : Icon.Stars,
                tintColor: route.id === "use" ? Color.Blue : Color.Purple,
              }}
              subtitle={
                route.issue ||
                (route.selected &&
                route.resolved &&
                route.selected !== route.resolved
                  ? `${route.selected} → ${route.resolved}`
                  : route.selected || "No selection")
              }
              keywords={[route.id, route.resolved, "clash", "route"]}
              accessories={delay ? [delay] : []}
              actions={
                <ActionPanel>
                  {route.choices.length > 0 && (
                    <Action.Push
                      title={`Choose ${title} Route`}
                      icon={Icon.Switch}
                      target={
                        <RoutePicker
                          initial={route}
                          refresh={routing.revalidate}
                        />
                      }
                    />
                  )}
                  {utilities}
                </ActionPanel>
              }
            />
          );
        })}
      </List.Section>
      {vpnStatus.data?.error || vpns?.length ? (
        <List.Section title="VPN">
          {vpnStatus.data?.error &&
            unavailable("VPNs Unavailable", vpnStatus.data.error)}
          {vpns?.map(connection)}
        </List.Section>
      ) : null}
    </List>
  );
}

function RoutePicker({
  initial,
  refresh,
}: {
  initial: Route;
  refresh: typeof loadRoutes;
}) {
  const { pop } = useNavigation();
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  const { data, isLoading, revalidate, error } = usePromise(
    checkRoute,
    [initial.id],
    {
      onError: async (error) => {
        await showToast({
          style: Toast.Style.Failure,
          title: "Could Not Test Routes",
          message: error.message,
        });
      },
    },
  );
  const { pending, run } = useActions();
  const route = data ?? initial;
  const title = routeNames[route.id];
  const test = (
    <Action
      title="Test Latencies"
      icon={Icon.Gauge}
      shortcut={{ modifiers: ["cmd"], key: "t" }}
      onAction={async () => {
        if (!isLoading) await revalidate();
      }}
    />
  );
  const note = isLoading
    ? "Testing…"
    : error
      ? "Test failed · ⌘T to retry"
      : route.recommended
        ? undefined
        : "No healthy route";

  function choose(name: string) {
    return run("switch", `Select ${title} Route`, async () => {
      try {
        await selectRoute(route, name, refresh);
      } finally {
        // The picker may still show the selection from before the write.
        if (mounted.current) pop();
      }
    });
  }

  return (
    <List
      navigationTitle={`Via · ${title}`}
      isLoading={isLoading || pending.size > 0}
      searchBarPlaceholder={`Search ${title} routes`}
    >
      {!route.choices.length && (
        <List.EmptyView
          title={route.issue || "No routes available"}
          actions={<ActionPanel>{test}</ActionPanel>}
        />
      )}
      <List.Section title={title} subtitle={note}>
        {route.choices.map((choice) => {
          const selected = route.selected === choice.name;
          const delay = latency(choice);
          const accessories: List.Item.Accessory[] = [];
          if (!error && !isLoading && route.recommended === choice.name)
            accessories.push({
              tag: { value: "Recommended", color: Color.Green },
            });
          if (delay) accessories.push(delay);
          else if (data && !isLoading && !error)
            accessories.push({ text: "No response" });
          return (
            <List.Item
              key={choice.name}
              title={choice.name}
              subtitle={
                choice.resolved !== choice.name ? choice.resolved : undefined
              }
              icon={
                selected
                  ? { source: Icon.CheckCircle, tintColor: Color.Green }
                  : Icon.Circle
              }
              accessories={accessories}
              actions={
                <ActionPanel>
                  <Action
                    title={selected ? "Keep Current Route" : "Select Route"}
                    icon={selected ? Icon.CheckCircle : Icon.Switch}
                    onAction={() => choose(choice.name)}
                  />
                  {test}
                </ActionPanel>
              }
            />
          );
        })}
      </List.Section>
    </List>
  );
}
