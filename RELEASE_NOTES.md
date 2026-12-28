# Coinpaper Lite 0.1.0-beta.3 — third public beta release

Coinpaper Lite is a periodic static wallpaper updater for GNOME, XFCE, Cinnamon,
MATE and LXQt. A systemd user timer fetches Coinbase data (with Kraken and
Bitstamp fallbacks), renders one frame with the bundled Coinpaper Core v0.1.4
and replaces the desktop wallpaper. Scenes, assets, ranges, city, size, desktop
and interval are changed manually in the PySide6 settings window or from the
CLI; there is no automatic scene rotation.

This is the third public beta release. It bundles Coinpaper Core v0.1.4 and
adds the L1/L2 improvements: read-only diagnostics (`./install.sh --check` and
`coinpaper-lite doctor`), English/Russian localization for diagnostics, CLI
help, installer/update and uninstall/restore messages, clearer installer/update
summaries and structured rollback errors, localized uninstall/restore output,
safer wallpaper-backup validation, and bilingual privacy and security
documents. The previously published 0.1.0-beta.2 archive
remains unchanged and bundles Core v0.1.3.

## What is included

- Five scenes: Aurora, Landscape, Zen, Terminal and Blueprint; assets BTC, ETH
  and SOL; ranges 1H, 24H, 7D and 30D.
- Coinpaper Core v0.1.4 scene updates: Aurora edge fade and latest-price halo,
  Blueprint high/low label spacing, Terminal price scale and current-price
  highlight, Landscape Sun/Moon lighting with varied stars, earthshine and a
  time-of-day beacon, and immediate target-color snap when a chart is paused.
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
- English/Russian localization for CLI help and argument errors, diagnostics,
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

## Verification

The beta.3 candidate passed 356 isolated tests. The final ZIP differs from
the hardware-tested candidate only in the English and Russian README and
CHANGELOG files.

- **Linux Mint MATE, one monitor.** All 15 checks passed. Updating from beta.2
  preserved settings, the wallpaper backup and the managed virtual environment.
  Diagnostics and offline refresh passed. Uninstall with `--purge` restored
  the exact wallpaper setting and retained the virtual environment.
- **Linux Mint XFCE, one monitor.** Fresh install, timer setup, diagnostics,
  offline refresh and uninstall succeeded. The tester confirmed the original
  wallpaper returned. The test recorded FAIL because it rejected systemd
  exit code 4 with `inactive` after removal of the timer unit. The automated
  comparison of wallpaper settings and checks of retained files did not run.

### Earlier versions

- Linux Mint XFCE, X11, 1920×1080: alpha.7, alpha.10, alpha.11 and the alpha.12
  short check (35/35: update from alpha.11, all scenes, timer, uninstall,
  wallpaper restore; earlier runs covered two monitors, scaling, sleep, reboot,
  HDMI hotplug and the settings window).
- Linux Mint MATE, 1920×1080: alpha.12 short check (27/27: fresh install with a
  managed virtualenv and PySide6 6.12.1, all five scenes, timer, uninstall,
  wallpaper restore); the user confirmed the exchange label is visible above
  the bottom panel.
- Earlier Lite versions in live sessions: Linux Mint 22.3 Cinnamon X11
  (alpha.2–alpha.6), Ubuntu 26.10 GNOME Wayland 3072×1728 (alpha.5 → alpha.6)
  and Lubuntu 26.04.1 LTS LXQt X11 (alpha.9).
- Beta.1 in isolation: update from alpha.12 preserving settings, clean install
  and uninstall with wallpaper restore.
- Beta.2 in isolation: the archive was built twice from the release commit with
  matching SHA-256, verified against Core v0.1.3 with `delivery.py`, and tested
  with clean install, update from beta.1 preserving settings, cache and backup,
  and uninstall with wallpaper restore.

The full environment table and remaining limitations are in
[README.md](README.md) and [README.ru.md](README.ru.md).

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
- No separate core installation is needed; Coinpaper Core v0.1.4 is bundled.

## Installation

1. Download `coinpaper-lite-0.1.0-beta.3.zip` and `SHA256SUMS`; verify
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

To update from 0.1.0-beta.2 or an earlier version, extract the new archive and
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
- Beta.3 desktop checks covered Linux Mint XFCE and MATE with one monitor.
  Cinnamon, GNOME and LXQt results apply to earlier versions.
- Clock-skew behavior was tested in isolation, not with a live system-clock
  shift; the southern-hemisphere Landscape orientation was checked offscreen,
  not on a physical desktop. Scaling, sleep, reboot, multi-monitor and the full
  MATE manual checklist were not repeated for every desktop. On XFCE,
  the tester accepted the default No at the `--remove-venv` prompt.
  Confirmed deletion of the virtual environment was tested only in isolation.
- Performance figures in README were measured with the earlier Core v0.1.3
  bundle and have not been re-measured for Core v0.1.4.
- An existing wallpaper backup belongs to the desktop that created it. Restore
  the wallpaper in the original desktop session before switching desktops.
- Quote requests are public HTTPS `GET` requests with an empty body to
  Coinbase, Kraken or Bitstamp. Coinbase receives the selected symbol, the
  granularity in seconds and Unix `start`/`end` bounds; Kraken receives the
  pair and candle interval in minutes; Bitstamp receives the pair, step in
  seconds and candle count. All requests include
  `User-Agent: Coinpaper-Core/0.1.4` and normal HTTP/TLS metadata such as the
  source IP address and standard headers. API keys, cookies, account names,
  device identifiers, city names, coordinates, configuration files and usage
  statistics are not sent; city lookup is local. See
  [PRIVACY.md](PRIVACY.md) for the complete endpoint table.
- The bundled Core is pinned to v0.1.4.
