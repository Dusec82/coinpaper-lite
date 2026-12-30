# Coinpaper Lite 0.1.0 — first stable release

Coinpaper Lite is a periodic static wallpaper updater for GNOME, XFCE, Cinnamon,
MATE and LXQt. A systemd user timer fetches Coinbase data (with Kraken and
Bitstamp fallbacks), renders one frame with the bundled Coinpaper Core v0.1.6
and replaces the desktop wallpaper. Scenes, assets, ranges, city, size, desktop
and interval are changed manually in the PySide6 settings window or from the
CLI; there is no automatic scene rotation.

This is the first stable release. It includes the beta.5 feature set and adds
no new features: application, installer, diagnostics, settings and uninstall
behavior are unchanged relative to beta.5. The previously published
0.1.0-beta.5 archive remains unchanged and bundles Core v0.1.6.

On 30 December 2026 the 0.1.0 candidate passed the final live hardware check
on Linux Mint XFCE X11 (`x86_64`, Python 3.14.4, one active monitor eDP-1 at
1920×1080): 17 PASS, 0 FAIL, 0 SKIP in 35 seconds. Only Linux Mint XFCE X11
has a completed 0.1.0 hardware check; results for other desktops below are
historical and apply only to the earlier Lite versions listed.

## What is included

- Five scenes: Aurora, Landscape, Zen, Terminal and Blueprint; assets BTC, ETH
  and SOL; ranges 1H, 24H, 7D and 30D.
- Coinpaper Core v0.1.6 with the unchanged 27-file manifest: night Landscape
  scenes show moonlit rock faces standing out against distant slopes and mist,
  twilight contrast that follows the balance of sunlight and moonlight, and
  clouds that gently dim the covered part of the Moon. Shader binaries and
  public interfaces are unchanged from Core 0.1.5; quote requests use
  `User-Agent: Coinpaper-Core/0.1.6`.
- A Russian/English PySide6 settings window and a desktop menu launcher. No
  process stays resident between timer runs.
- Installation into the user account without `sudo`: an optional user
  virtualenv with PySide6 6.12.1, desktop and resolution detection, a settings
  launcher and systemd user service/timer units. A system Python with exactly
  PySide6 6.12.1 is used without creating a managed virtualenv.
- Read-only environment diagnostics via `./install.sh --check` and installed
  diagnostics via `coinpaper-lite doctor`, with human-readable English/Russian
  reports and a language-independent `--json` output. Checks cover the OS,
  x86-64-v2 CPU features, Python modules, PySide6/Qt, disk and permissions,
  desktop tools/schema/resolution, configuration, user systemd/timer and PATH;
  `doctor` also checks the installed package, metadata, interpreter and
  managed virtualenv.
- English/Russian localization for diagnostics, CLI help and argument errors,
  installation/update summaries, first-apply and timer handling, structured
  errors and uninstall/restore messages. A valid configured `language` takes
  priority over the locale; JSON output is language-neutral. Routine success
  output of `init`, `apply`, `render`, `status` and `stats` remains English.
- Unified installation/update summary with installation type, paths, systemd
  units, desktop launcher, PATH hint, wallpaper/timer states, result and
  copyable shell-quoted commands. First-apply timeout or start errors keep the
  application installed, continue timer setup and print a retry command;
  `--no-systemctl` takes priority over `--enable`.
- Structured installation/update/rollback errors separated into cause,
  consequences, technical details and recommended action, distinguishing
  successful and incomplete rollback and preserving paths of backups, previous
  packages and partial virtualenvs. Recommendations do not bypass protections
  or advise deleting user files.
- Saving the previous wallpaper settings and restoring them on `restore` or
  uninstall. GSettings validates the complete backup before writing and reports
  malformed keys as a backup error; XFCE remains compatible with legacy numeric
  string `style` values. Uninstall keeps the installer-managed virtualenv by
  default and prints its path and size; only explicit, confirmed
  `--remove-venv` removes it, and `--purge` removes configuration, state and
  cache but not the virtualenv. Uninstall/restore output and summaries are
  localized and list removed, restored and kept paths; the `--remove-venv`
  confirmation defaults to `No`.
- Atomic application updates with rollback, symlink-safe file handling,
  cycle statistics and isolated tests.
- Bilingual [PRIVACY.md](PRIVACY.md), [PRIVACY.ru.md](PRIVACY.ru.md),
  [SECURITY.md](SECURITY.md) and [SECURITY.ru.md](SECURITY.ru.md), included in
  the release archive.

## Compatibility and verification

Desktop support is based on the following live evidence. Desktop package
versions were not recorded in the historical logs; the table names the verified
distribution and desktop session rather than claiming every version of each
desktop environment.

| Desktop | Verified environment | Verified Lite versions | Verification scope and limits |
|---|---|---|---|
| XFCE | Linux Mint, XFCE, X11, x86_64, Python 3.14.4 | 0.1.0 | Final hardware check on 30 December 2026, one active monitor eDP-1 1920×1080: installed published beta.5, fetched live quotes and changed settings; updated to 0.1.0 with Core 0.1.6; preserved configuration, wallpaper backup, quote cache and managed virtualenv; timer enabled and active before and after update; `doctor` in Russian and English with matching normalized JSON; successful `apply --offline`, `status`, `--units-only`; uninstall declined virtualenv removal; timer stopped and exact original XFCE wallpaper properties restored byte-for-byte. 17 PASS, 0 FAIL, 0 SKIP in 35 s. Actual periodic timer firing was not tested. The check ran on candidate `f349d9d`; the final 0.1.0 archive differs only in documentation. No live 0.1.0 checks were performed on other desktops. |
| Cinnamon | Linux Mint 22.3 (Zena), Cinnamon, X11, 1920×1080, Python 3.12.3 | alpha.2, alpha.4, alpha.5 → alpha.6 | Historical results for earlier versions only; no live 0.1.0 check. Fresh install with managed virtualenv and PySide6 6.12.1, live Coinbase cycles and timer, update preserving configuration/backup/virtualenv, settings window from the menu, uninstall and wallpaper restore; alpha.5→alpha.6 39 PASS. No live check after alpha.6. |
| XFCE (historical) | Linux Mint 27 (Adrien), XFCE, X11, 1920×1080, Python 3.14.4 | alpha.7, alpha.10, alpha.11, alpha.12, beta.3 | Historical results for earlier versions only; not a 0.1.0 check on this environment. alpha.10: two monitors, sleep and reboot. alpha.11: HDMI-3 hotplug and return, settings window, XRandR transform scaling, sleep and reboot (48 PASS, 1 accepted exception for a pre-existing `current.png` path on another property). alpha.12: update and restore, all scenes, timer, uninstall (35 PASS). beta.3: fresh install with managed virtualenv, diagnostics EN/RU, offline refresh, unit regeneration and uninstall; wallpaper restoration visually confirmed. The beta.3 automated A6 stopped on a test-kit timer defect (fixed in L3.3); the 0.1.0 check above used the corrected kit and closed that gap. Debian 13 Xfce 4.20.1 is unsupported on CPUs without x86-64-v2. |
| MATE | Linux Mint MATE, X11, 1920×1080, Python 3.14.4 | alpha.7, alpha.12, beta.2 → beta.3 | Historical results for earlier versions only; no live 0.1.0 check. alpha.12: fresh install, all five scenes with live Coinbase, timer, uninstall and restore (27 PASS); user confirmed the exchange label above the bottom panel. beta.3: update from beta.2 (15/15) preserving settings, wallpaper backup and managed virtualenv; diagnostics and offline refresh passed; uninstall with `--purge` restored the exact GSettings value and kept the virtualenv. One monitor and managed virtualenv only. |
| GNOME | Ubuntu 26.10 (Stonking Stingray), GNOME, Wayland, 3072×1728, Python 3.14.8 | alpha.5 → alpha.6 | Historical results for earlier versions only; no live 0.1.0 check. Install with an existing virtualenv, update preserving configuration/backup/virtualenv, live Coinbase timer cycle, uninstall and system wallpaper restore (43 PASS). No live check after alpha.6. |
| LXQt | Ubuntu 26.04.1 LTS / Lubuntu (Resolute Raccoon), LXQt, X11, 1920×1080, Python 3.14.4 | alpha.9 | Historical results for earlier versions only; no live 0.1.0 check. QEMU/KVM: install, live Coinbase timer and wallpaper restore (37 PASS). Physical laptop: install with managed virtualenv, live timer, visible label above the panel, uninstall and system wallpaper restore (38 PASS). No live check after alpha.9. |

The 0.1.0 candidate passed 356 isolated tests. In isolated checks it passed a
clean install, an update from the published beta.5 archive preserving
configuration, wallpaper backup, quote cache and managed virtualenv, and
uninstall with exact wallpaper restore. Static Landscape frames rendered
offscreen in software Qt with bundled Core 0.1.6 were also checked.

The final live hardware check was completed on 30 December 2026 on Linux Mint
XFCE X11 (`x86_64`, Python 3.14.4, one active monitor eDP-1 at 1920×1080):
17 PASS, 0 FAIL, 0 SKIP in 35 seconds. It installed published beta.5, fetched
live quotes and changed settings, updated to 0.1.0 with Core 0.1.6, preserved
configuration, wallpaper backup, quote cache and managed virtualenv, confirmed
timer enabled/active before and after the update, checked `doctor` in Russian
and English with matching normalized JSON, passed `apply --offline`, `status`
and `--units-only`, uninstalled while declining virtualenv removal, stopped the
timer and restored the original XFCE wallpaper properties byte-for-byte.
Actual periodic timer firing was not tested in this run. The check ran on
candidate `f349d9d`; the final 0.1.0 archive differs from the checked archive
only in documentation.

No live 0.1.0 checks were performed on Cinnamon, MATE, GNOME or LXQt; their
results above are historical. Beta.4 and beta.5 were verified in isolation only.
The Core 0.1.6 Landscape changes were visually confirmed on physical hardware
during Core acceptance and used in other Coinpaper editions; that does not
replace a Lite live desktop check.

### Earlier versions

- **Linux Mint MATE, one monitor (beta.3).** All 15 checks passed with the
  corrected L3.3 kit.
- **Linux Mint XFCE, one monitor (beta.3).** Fresh installation, timer setup,
  diagnostics in English and Russian, offline refresh, unit regeneration and
  uninstall succeeded; the tester visually confirmed wallpaper restoration.
  The automated run recorded FAIL because its test kit rejected systemd exit
  code 4 with `inactive` after the timer unit was removed and stopped before
  comparing XFCE properties and retained files.
- Linux Mint XFCE alpha.7, alpha.10, alpha.11 and alpha.12; Linux Mint MATE
  alpha.12; Linux Mint Cinnamon alpha.2–alpha.6; Ubuntu 26.10 GNOME alpha.5 →
  alpha.6; Lubuntu 26.04.1 LTS LXQt alpha.9.
- Beta.1 and beta.2 in isolation: clean install, update preserving settings,
  cache and backup, and uninstall with wallpaper restore.

## Requirements

- Linux on `x86_64` with full **x86-64-v2** CPU support: SSE3, SSSE3, SSE4.1,
  SSE4.2, POPCNT, CMPXCHG16B and LAHF/SAHF. x86-64-v1 CPUs are not supported.
- Python 3.10 or newer with SQLite and TLS, PySide6 6.12.1 with Qt Quick,
  Shapes and Effects, a working offscreen rendering context, and system time
  zone data. `python3-venv` is needed if the installer creates a virtualenv.
- Desktop tools: `gsettings` for GNOME/Cinnamon/MATE, `xfconf-query` and
  `xrandr` for XFCE, or `pcmanfm-qt` for LXQt; systemd user units for
  automatic refreshes.
- Network access for the PySide6 download when no suitable Python/PySide6 is
  present, and for live quote requests. Cached quotes are used offline.
- No separate core installation is needed; Coinpaper Core v0.1.6 is bundled.

## Installation

1. Download `coinpaper-lite-0.1.0.zip` and `SHA256SUMS`; verify
   `sha256sum -c SHA256SUMS`.
2. Extract the archive into a fresh directory.
3. Optionally run `./install.sh --check` from the extracted directory for a
   read-only environment check (add `--json` for JSON). It does not install
   files or change the desktop.
4. Run `./install.sh` as your desktop user. The installer applies the first
   wallpaper and enables the user timer.
5. Open **Coinpaper Lite Settings** from the application menu or run
   `~/.local/bin/coinpaper-lite settings`. After installation,
   `~/.local/bin/coinpaper-lite doctor` checks the installed copy.

To update from 0.1.0-beta.5 or an earlier version, extract the new archive and
run `./install.sh` again; configuration, the saved wallpaper backup, quote
cache and the virtualenv are preserved.

To remove, run `~/.local/bin/coinpaper-lite uninstall` or `./uninstall.sh`. The
previous wallpaper is restored, and the application, launcher and timer units
are removed. Configuration, measurements and the virtualenv remain unless
`--purge` is passed; the virtualenv is removed only by the confirmed
`--remove-venv` option.

## Known limitations

- One static frame is rendered per timer run, and one image is applied to all
  monitors; per-monitor scenes are not included.
- Scenes, assets, ranges, city and interval are changed manually; there is no
  automatic rotation.
- The 0.1.0 live hardware check covered Linux Mint XFCE X11 with one monitor
  only; actual periodic timer firing was not tested in that run. No live 0.1.0
  checks were performed on Cinnamon, MATE, GNOME or LXQt; their results apply
  only to earlier versions. Beta.4 and beta.5 were verified in isolation only.
  Beta.3 desktop checks covered Linux Mint XFCE and MATE with one monitor;
  Cinnamon, GNOME and LXQt results apply to earlier alpha versions and exact
  desktop package versions were not recorded.
- Scaling, sleep, reboot, multi-monitor and the full MATE manual checklist were
  not repeated for every desktop. Confirmed deletion of the virtualenv with
  `--remove-venv` was tested only in isolation, and on XFCE the tester accepted
  the default No at the prompt.
- Clock-skew behavior was tested in isolation, not with a live system-clock
  shift; the southern-hemisphere Landscape orientation was checked offscreen,
  not on a physical desktop.
- Performance figures in README were measured with the earlier Core v0.1.3
  bundle and have not been re-measured for Core v0.1.4–v0.1.6.
- An existing wallpaper backup belongs to the desktop that created it. Restore
  the wallpaper in the original desktop session before switching desktops.
- Confidential vulnerability reports can be sent through GitHub Private
  Vulnerability Reporting at
  <https://github.com/Dusec82/coinpaper-lite/security/advisories/new>; no
  response-time commitment or support SLA is offered. See
  [SECURITY.md](SECURITY.md) for details.
- Quote requests are public HTTPS `GET` requests with an empty body to
  Coinbase, Kraken or Bitstamp. Coinbase receives the selected symbol, the
  granularity in seconds and Unix `start`/`end` bounds; Kraken receives the
  pair and candle interval in minutes; Bitstamp receives the pair, step in
  seconds and candle count. All requests include
  `User-Agent: Coinpaper-Core/0.1.6` and normal HTTP/TLS metadata such as the
  source IP address and standard headers. API keys, cookies, account names,
  device identifiers, city names, coordinates, configuration files and usage
  statistics are not sent; city lookup is local. See
  [PRIVACY.md](PRIVACY.md) for the complete endpoint table.
- The bundled Core is pinned to v0.1.6.
