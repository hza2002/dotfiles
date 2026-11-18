# OpenConnect + ocproxy Path

Use this path for Cisco-compatible VPNs implemented without vendor software. The current CUHK(SZ) setup supports only OpenConnect plus ocproxy; do not add a Cisco-client fallback.

## Layout

```text
~/.local/bin/via                         school on | off | status
~/.config/via/school.credentials         username and password (0600)
~/.local/var/log/via-school.log          lifecycle log (0600)
~/.local/var/run/via-school/             OpenConnect and ocproxy PID state (0700)
127.0.0.1:11080                          ocproxy SOCKS5 listener
```

## Configure CUHK(SZ)

1. Install and update `openconnect` and `ocproxy` with Homebrew:

```bash
brew install openconnect ocproxy
```

Use normal Homebrew maintenance to keep both packages current. `via` only manages the VPN lifecycle.

2. Run `via school on`. The first run prompts for the username and password and writes the credentials file. Never print or commit it.
3. Add this outbound to the active proxies enhancement selected by `profiles.yaml -> option.proxies`:

```yaml
prepend:
  - name: school-vpn
    type: socks5
    server: 127.0.0.1
    port: 11080
    udp: false
```

4. Clash Verge Rev adds proxies-enhancement entries to the first selector group.
Bind a per-profile script that removes `school-vpn` from explicit groups while
leaving the top-level outbound intact:

```javascript
function main(config) {
  for (const group of config["proxy-groups"] ?? []) {
    if (Array.isArray(group.proxies)) {
      group.proxies = group.proxies.filter(
        (name) => name !== "school-vpn",
      );
    }
  }
  return config;
}
```

Keep the native proxies and rules enhancements as the functional source of
truth. The script owns presentation only, so a script failure makes the outbound
visible again without removing School VPN routing.

5. Add only verified private hosts to the active rules enhancement selected by
   `profiles.yaml -> option.rules`. `sis.cuhk.edu.cn` and
   `myportal.cuhk.edu.cn` resolve publicly but serve private content. CUHK hosts
   with public DNS and public HTTP responses must remain on normal Clash
   routing. Prepend the rules so they win over `private-domain` and the final
   `Match` rule:

```yaml
prepend:
  - DOMAIN,sis.cuhk.edu.cn,school-vpn
  - DOMAIN,myportal.cuhk.edu.cn,school-vpn
  - DOMAIN,vpn.cuhk.edu.cn,DIRECT
```

6. The `vpn.cuhk.edu.cn` DIRECT rule keeps the gateway off the proxy chain. It
   is sufficient while the gateway resolves through fake-IP. For stronger
   isolation, also add `vpn.cuhk.edu.cn` to `fake-ip-filter`, add
   `IP-CIDR,<current-public-ip>/32,DIRECT,no-resolve` to the same prepend list,
   and add that address to the TUN `route-exclude-address`. Re-resolve the IP
   before assuming an existing exception is current.
7. Re-apply the active profile, validate and reload Mihomo, then test with the
   school VPN both off and on. Confirm that the top-level outbound exists
   exactly once, no explicit proxy group contains it, and the private-host
   rules still target it.

`via` must use the `CUHK(SZ)` auth group and `--no-xmlpost`. OpenConnect runs in native background mode with a PID file and launches `ocproxy` through `--script-tun`.

## Enhancement Binding

The proxies, rules, and script snippets are local Clash Verge enhancements, not
part of the remote subscription. `profiles.yaml` binds them to the selected
profile through `option.proxies`, `option.rules`, and `option.script`. A
subscription update replaces only the downloaded profile file; Clash Verge
re-applies the enhancements on every render, so daily updates keep them.

They do not survive deleting and re-importing the profile (the new entry gets a
new UID and loses the binding), a Clash Verge data reset, or a new machine.
Recreate them from the snippets above. Do not put `school-vpn` into the
generated subscription in `~/repo/proxy`: the loopback SOCKS dependency is
Mac-only and belongs to this local consumer layer.

## Diagnose

Inspect the path from the client outward:

```bash
via school status
lsof -nP -iTCP:11080 -sTCP:LISTEN
tail -n 20 ~/.local/var/log/via-school.log
curl --proxy socks5h://127.0.0.1:11080 -sk -o /dev/null \
  -w "%{http_code} %{time_total}s\n" https://sis.cuhk.edu.cn/
curl --noproxy '*' -sk -o /dev/null -w "%{http_code} %{time_total}s\n" \
  https://sis.cuhk.edu.cn/
```

If startup fails, require a nonzero exit, show the final log entries, stop an unhealthy OpenConnect process, remove a stale ocproxy listener, and then retry. If authentication fails but the web portal works, confirm the auth group and `--no-xmlpost` before changing credentials.

### Connected but a private host still fails

Run the two probe commands above. A 200 through
`socks5h://127.0.0.1:11080` with a failing system path means `via`,
OpenConnect, and ocproxy are healthy and the fault is in Clash routing.

Inspect the rendered configuration and the live controller:

```bash
CLASH="$HOME/Library/Application Support/io.github.clash-verge-rev.clash-verge-rev"
rg -n "school-vpn|sis\.cuhk|myportal\.cuhk|vpn\.cuhk" "$CLASH/clash-verge.yaml"

SOCK="/var/run/clash-verge-service/users/$(id -u)/verge-mihomo.sock"  # Service mode
# SOCK="$TMPDIR/verge-mihomo.sock"                                   # sidecar mode
curl -s --unix-socket "$SOCK" http://localhost/proxies
curl -s --unix-socket "$SOCK" http://localhost/rules
```

The rendered `rules:` list must start with the CUHK rules, `proxies:` must
contain exactly one `school-vpn`, and no explicit selector group may contain it.
If any is missing, the active profile's enhancement files were reset to empty
templates or the profile was re-imported without the `option` binding. Restore
the snippets and re-apply the profile; do not change `via`.

Observed on 2026-10-20: the active profile had been re-created on 2026-09-23
with new enhancement UIDs, leaving the proxies, rules, and script files as empty
templates. `via school status` reported `connected` and the SOCKS probe returned
200, but `sis.cuhk.edu.cn` fell through to `节点选择` and the system path timed
out. Restoring the three files fixed it without touching the VPN.

## Retire a School VPN

1. Run `via school off` and verify port `11080` has no listener.
2. Remove `school-vpn`, its private-host rules, and organization gateway exceptions from persistent enhancements. Re-apply, validate, reload, and search the rendered config for school markers.
3. Delete `~/.config/via/school.credentials`, `~/.local/var/log/via-school.log`, and the empty runtime state directory.
4. Remove organization-specific history or backups only when they contain a gateway, username, credential, or private domain.
5. Keep `via`, OpenConnect, ocproxy, and this skill when the reusable toolchain remains useful. Vendor Cisco software is not part of this path.
