![zapret2-wrt](https://raw.githubusercontent.com/DaDoro/zapret2-wrt/main/docs/assets/social-preview.png)

# zapret2-wrt

[Русский](https://github.com/DaDoro/zapret2-wrt/blob/main/README.md) | English

[![Release](https://img.shields.io/github/v/release/DaDoro/zapret2-wrt?label=release)](https://github.com/DaDoro/zapret2-wrt/releases)
[![Docs](https://img.shields.io/badge/docs-GitHub%20Pages-4f46e5)](https://dadoro.github.io/zapret2-wrt/)
[![OpenWrt](https://img.shields.io/badge/OpenWrt-23.05%20%7C%2024.10%20%7C%2025.12%2B-00b5e2)](https://dadoro.github.io/zapret2-wrt/install/)
[![CI](https://github.com/DaDoro/zapret2-wrt/actions/workflows/ci-test.yml/badge.svg)](https://github.com/DaDoro/zapret2-wrt/actions/workflows/ci-test.yml)
[![License](https://img.shields.io/github/license/DaDoro/zapret2-wrt)](https://github.com/DaDoro/zapret2-wrt/blob/main/LICENSE)
[![Core APK](https://img.shields.io/badge/core%20apk-472%20KiB-22c55e)](https://github.com/DaDoro/zapret2-wrt/releases)

Native **OpenWrt** package for [`bol-van/zapret2`](https://github.com/bol-van/zapret2) (`nfqws2` v1.0.9 + Lua) with a [`Flowseal/zapret-discord-youtube`](https://github.com/Flowseal/zapret-discord-youtube) v2.0+ strategy converter and validator, **LuCI** web interface (EN/RU), and a built-in Strategy Tester for **YouTube** and **Discord**. Built for `fw4` (`nftables`) with prebuilt **APK** (OpenWrt 25.12+) and **IPK** (OpenWrt 23.05 / 24.10) packages across 11 architectures.

**Target OS:** OpenWrt 23.05 / 24.10 (`.ipk` / `opkg`) and OpenWrt 25.12+ (`.apk` / `apk`) with `fw4` (`nftables`).  
**License:** [MIT](https://github.com/DaDoro/zapret2-wrt/blob/main/LICENSE). **Changelog:** [CHANGELOG.md](https://github.com/DaDoro/zapret2-wrt/blob/main/CHANGELOG.md).  
**Sole mandatory core dependency:** `kmod-nft-queue` (zero `python`, `jq`, `bash`, or mandatory `curl`).

---

## Install in 3 Steps

1. **Connect to your router via SSH** from a terminal on your PC *(Windows: `Win + X` → Terminal / PowerShell; macOS / Linux: Terminal; use your LuCI password — typing is hidden)*:
   ```sh
   ssh root@192.168.1.1
   ```
2. **Paste one command** *(recommended with `--add-feed`)* and press `Enter` *(auto-detects `apk`/`opkg` and architecture, checks free flash and `SHA256SUMS`; on OpenWrt 25.12+ after `Proceed? [y/N]` confirmation, explicitly installs the public key `/etc/apk/keys/zapret2-wrt.rsa.pub` and adds the signed feed so `apk` verifies signatures without `--allow-untrusted`)*:
   ```sh
   uclient-fetch -qO /tmp/install.sh https://raw.githubusercontent.com/DaDoro/zapret2-wrt/main/scripts/install.sh && sh /tmp/install.sh --add-feed
   ```
   *(If you prefer not to add a key to `/etc/apk/keys/`, omit `--add-feed` — packages are still verified against `SHA256SUMS` and `/etc/apk/keys/` stays untouched.)*
3. **Open `http://192.168.1.1`** → **Services → Zapret2** → click **Fix automatically** if `fw4_offload_conflict` appears, then open **Strategy Tester**, run a test, and click **Apply Winner**.

> **Can I install directly in the LuCI browser UI (without SSH)?**  
> Yes on **OpenWrt 23.05 / 24.10 (`opkg`)** via *System → Software → Download and install package / Upload Package* (install `kmod-nft-queue`, then core `.ipk`, then LuCI `.ipk`).  
> On **OpenWrt 25.12+ (`apk`)**, packages and the feed are cryptographically signed. After trusting the repository public key once (automatically via `install.sh --add-feed`, or with `uclient-fetch -qO /etc/apk/keys/zapret2-wrt.rsa.pub https://dadoro.github.io/zapret2-wrt/apk/zapret2-wrt.rsa.pub`), LuCI *System → Software* (`Update lists`, `Install`, `Upgrade`, URL install, and `Upload Package`) also works without `UNTRUSTED signature`.  
> Full manual/feed instructions, key removal, and all 11 architectures: [Installation](https://dadoro.github.io/zapret2-wrt/install/). Migrating from `remittor/zapret-openwrt`? See the [migration guide](https://dadoro.github.io/zapret2-wrt/MIGRATION/).

---

## Why `zapret2-wrt`

- **`nfqws2` + Lua & Flowseal 2.0+ presets out of the box** — instead of manually porting Windows `.bat` scripts, strategies (`general_ALT13`, etc.) are converted and verified with `nfqws2 --dry-run` at build time and before every apply.
- **Tiny footprint with no extra daemon** — `471.7 KiB` `.apk` / `470.5 KiB` `.ipk` (core), `64.0 KiB` `.apk` / `64.5 KiB` `.ipk` (LuCI), `~1.4–1.9 MiB` RSS, and **`0 B` idle RAM** for UI, API, and hooks (fits 16 MiB flash / 128 MiB RAM routers).
- **Safe `fw4` / `nftables` + `flowoffload=hardware`** — detects and fixes `fw4_offload_conflict` in 1 click while keeping **`~900 Mbps`** on a 1 Gbps IPoE link (MT7621).
- **Zero-Brick reliability & built-in Strategy Tester** — `procd` with `respawn`, atomic `apply` with `last-good/` snapshot and auto-`rollback`, safe preset benchmarking (`current`, `quick`, `all`, `youtube`, `custom`) with automatic restore.
- **Native `.apk` & `.ipk` packages + open API** — 11 OpenWrt architectures, SHA-256-verified GitHub Pages feeds, 34 `ubus` methods, `hooks.d/`, optional Watchdog, and automatic `sysupgrade` persistence.

---

## Features

- **Up-to-date engine & presets:** `nfqws2` v1.0.9 with Lua libraries and Flowseal 2.0+ presets (`general_ALT13`, etc.), validated via `nfqws2 --dry-run` at build time.
- **Zero-Brick reliability:**
  - `procd` with automatic `respawn`;
  - mandatory `nfqws2 --dry-run` validation before apply;
  - atomic `apply` with a `last-good/` snapshot and automatic `rollback` on failure;
  - `fw4_offload_conflict` detection with a 1-click fix.
- **Built-in Strategy Tester:** safe comparison of presets (`current`, `quick`, `all`, `youtube`, `custom` up to 30 URLs) with Step-0 baseline, automatic restoration of the previous strategy, live progress, 1-click winner apply, and `.txt` report export.
- **Tiny footprint:** zero idle RAM overhead for UI, API, and hooks (no extra daemon, no second `uhttpd`) — designed for **16 MiB flash / 128 MiB RAM** routers.
- **Open automation:** unified `ubus` API (34 methods: 16 read + 18 write), `zapret2-ctl` CLI, `/var/run/zapret2/status.json` (`schema: 1`), `ubus send zapret2.event`, `/etc/zapret2-wrt/hooks.d/*.sh` hooks, and optional cron Watchdog.
- **Upgrade & sysupgrade safe:** `/etc/config/zapret2` and `/etc/zapret2-wrt/` are automatically registered in `/etc/sysupgrade.conf` by `90-zapret2-wrt` and preserved across package upgrades and `sysupgrade`.

---

## Supported Architectures

Packages are built for **11 OpenWrt targets** from **6 static `nfqws2` binaries** (`linux-mipsel`, `linux-mips`, `linux-arm64`, `linux-arm`, `linux-x86_64`, `linux-riscv64`):

- `mipsel_24kc`, `mips_24kc`
- `aarch64_cortex-a53`, `aarch64_cortex-a72`, `aarch64_cortex-a76`, `aarch64_generic`
- `arm_cortex-a7`, `arm_cortex-a9`, `arm_cortex-a15_neon-vfpv4`
- `x86_64`
- `riscv64_generic`
- `luci-app-zapret2-wrt` (`noarch` for `.apk` / `all` for `.ipk`)

---

## Real Hardware Benchmarks

Measured on a **Xiaomi Mi Router 4A Gigabit v1** (`ramips/mt7621`, `mipsel_24kc`, 16 MiB flash / 128 MiB RAM, OpenWrt 25.12.5, 1 Gbps IPoE ISP):

| Metric | Value | Budget / Note |
| --- | --- | --- |
| `zapret2-wrt` package size (`mipsel_24kc`) | **471.7 KiB** `.apk` / **470.5 KiB** `.ipk` | Flash budget: ≤ 700 KiB |
| `luci-app-zapret2-wrt` package size (`noarch`/`all`) | **64.0 KiB** `.apk` / **64.5 KiB** `.ipk` | Flash budget: ≤ 70 KiB |
| `nfqws2` RSS memory | **~1.4–1.9 MiB** | Active process |
| Idle UI / API / hooks RAM | **0 B** | No extra daemon, no second `uhttpd` |
| Speedtest (`flowoffload=hardware`) | **~900 Mbps** | On a 1 Gbps IPoE link |
| Core dependency | **`kmod-nft-queue`** | No `python`, `jq`, `bash`, or `curl` |

### Real-World Case: YouTube Tuning on MTS ISP

The built-in Strategy Tester (`zapret2-ctl test start --mode youtube`) automatically discovered on MTS ISP:

- `general_ALT13` with `youtube_ws=ws-disorder2` / `ws-disorder` / `ws-fake`: **`3/5`** (`tls_reset` on `redirector.googlevideo.com` and `manifest.googlevideo.com`);
- `general_ALT13` with `youtube_ws=disabled`: **`5/5`**.

---

## LuCI Web Interface

After installation, open **Services → Zapret2** (`Службы → Zapret2`). Available in English and Russian with 5 tabs:

1. **Overview** — service state, health (`ok` / `degraded` / `down` / `stopped`), active strategy, `nfqueue` packet/drop counters, uptime, RSS memory, versions, `fw4_offload_conflict` banner, and quick actions.
2. **Strategies** — preset grid, Flowseal 2.0+ toggles (`game_filter`, `ipset_mode`, `youtube_ws`, `autohostlist`, active fake payloads), custom `.bin` upload (≤ 16 KiB), Flowseal `.bat` importer, Expert mode (`custom.profile` with `--dry-run`), and sticky deferred-apply bar.
3. **Strategy Tester** — `current`, `quick`, `all`, `youtube`, and `custom` (up to 30 URLs) modes, Step-0 Baseline, live progress, 1-click Apply, and `.txt` report export.
4. **Lists & Devices** — `check-domain` lookup, 6 editable lists (URL/duplicate auto-clean, > 128 KiB UI guard), and live DHCP/ARP LAN device exclusions (IP/CIDR/MAC) in `nftables`.
5. **Settings & Diagnostics** — Network & Offload, Integration (API / `hooks.d/` / Watchdog), Diagnostics (temporary 5-min debug log, `logread`, `nft_dump`, Rollback, Backup & Restore `.tar.gz`), and Updates.

Full walkthrough: [LuCI & Strategy Tester](https://dadoro.github.io/zapret2-wrt/luci/).

---

## CLI (`zapret2-ctl`) & UCI

Common commands: `zapret2-ctl status [--json]`, `zapret2-ctl apply [--reason <text>]`, `zapret2-ctl rollback`, `zapret2-ctl test start --mode youtube`, `zapret2-ctl devices <list|exclude|include>`, `zapret2-ctl list <clean|add|remove|show|stats>`, `zapret2-ctl check-domain <host>`, `zapret2-ctl update <check|presets|sync-cron>`.

Full command table, `/etc/config/zapret2` schema, and router directory layout: [CLI & UCI](https://dadoro.github.io/zapret2-wrt/cli/).

---

## Automated CI/CD Sync

Two scheduled GitHub Actions workflows live in `.github/workflows/`:

- **Upstream Sync** (`upstream-sync.yml`, daily at `03:00 UTC`) — tracks the latest `bol-van/zapret2` release, verifies SHA-256 of all 6 static binaries, converts and validates Flowseal presets via `nfqws2 --dry-run`, builds `.apk` and `.ipk` packages for all 11 architectures plus LuCI, enforces flash budgets (700 KiB / 70 KiB), publishes a GitHub Release with `SHA256SUMS`, and deploys the GitHub Pages feed.
- **Presets Sync** (`presets-sync.yml`, daily at `04:00 UTC`) — checks `Flowseal/zapret-discord-youtube` HEAD against the published `presets-latest/manifest.json`, runs conversion and `--dry-run` validation, and publishes the rolling `presets-latest` bundle.

---

## FAQ

- **Why does `fw4_offload_conflict` appear?** — Global `firewall.@defaults[0].flow_offloading='1'` bypasses the `nftables` hook. Fix in 1 click in LuCI or via `ubus call zapret2 fix_fw4_offload`; built-in `flowoffload=hardware` preserves ~900 Mbps.
- **YouTube videos fail with `tls_reset`?** — Try disabling `youtube_ws` (`zapret2-ctl set-toggle youtube_ws disabled && zapret2-ctl apply --reason youtube`) or run `zapret2-ctl test start --mode youtube`.
- **Will it fit on a 16 MiB flash router?** — Yes: `zapret2-wrt` is 471.7 KiB `.apk` / 470.5 KiB `.ipk`, LuCI is 64.0 KiB / 64.5 KiB. You can also skip LuCI with `--no-luci`.
- **How do I exclude a TV, console, or work PC?** — Use LuCI (**Lists & Devices**) or `zapret2-ctl devices exclude <IP|CIDR|MAC>`; exclusions apply live in `nftables` without restarting `nfqws2`.
- **Are settings kept across `sysupgrade`?** — Yes, `90-zapret2-wrt` adds `/etc/config/zapret2` and `/etc/zapret2-wrt/` to `/etc/sysupgrade.conf`.

Full answers: [FAQ](https://dadoro.github.io/zapret2-wrt/FAQ/).

---

## Documentation

- [Documentation Site (GitHub Pages)](https://dadoro.github.io/zapret2-wrt/)
- [Installation (`apk` / `opkg` / feeds / 11 architectures)](https://dadoro.github.io/zapret2-wrt/install/)
- [LuCI Web Interface & Strategy Tester](https://dadoro.github.io/zapret2-wrt/luci/)
- [Migrating from `remittor/zapret-openwrt`](https://dadoro.github.io/zapret2-wrt/MIGRATION/)
- [Integration API, `hooks.d/`, Telegram / Home Assistant & Watchdog](https://dadoro.github.io/zapret2-wrt/INTEGRATION/)
- [CLI (`zapret2-ctl`) & UCI Reference](https://dadoro.github.io/zapret2-wrt/cli/)
- [FAQ](https://dadoro.github.io/zapret2-wrt/FAQ/)

---

## License & Credits

- License: [MIT](https://github.com/DaDoro/zapret2-wrt/blob/main/LICENSE).
- DPI bypass engine: [`bol-van/zapret2`](https://github.com/bol-van/zapret2) (`nfqws2` and Lua libraries).
- Strategy presets: [`Flowseal/zapret-discord-youtube`](https://github.com/Flowseal/zapret-discord-youtube).
