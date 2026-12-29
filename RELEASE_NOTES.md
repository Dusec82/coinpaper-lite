# Coinpaper Lite 0.1.0-beta.5 — fifth public beta release

Coinpaper Lite is a periodic static wallpaper updater for GNOME, XFCE, Cinnamon,
MATE and LXQt. A systemd user timer fetches Coinbase data (with Kraken and
Bitstamp fallbacks), renders one frame with the bundled Coinpaper Core v0.1.6
and replaces the desktop wallpaper. Scenes, assets, ranges, city, size, desktop
and interval are changed manually in the PySide6 settings window or from the
CLI; there is no automatic scene rotation.

This is the fifth public beta release. It bundles Coinpaper Core v0.1.6 and
adds no new Lite features: the release carries the moonlit Landscape update
from Core 0.1.6 and keeps the beta.4 diagnostics, localization, installer/update
and uninstall/restore behavior. The previously published 0.1.0-beta.4 archive
remains unchanged and bundles Core v0.1.5.

## What is included

- Five scenes: Aurora, Landscape, Zen, Terminal and Blueprint; assets BTC, ETH
  and SOL; ranges 1H, 24H, 7D and 30D.
- Coinpaper Core v0.1.6 scene update: night Landscape scenes show moonlit rock
  faces standing out against distant slopes and mist, twilight contrast that
  follows the balance of sunlight and moonlight, and clouds that gently dim the
  covered part of the Moon. Only `Landscape.js`, `Sky.js` and the HTTP client
  version in `scripts/quotes.py` change in the runtime; shader binaries,
  public interfaces and the 27-file manifest are unchanged from Core 0.1.5,
  and quote requests use `User-Agent: Coinpaper-Core/0.1.6`.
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

The beta.5 candidate passed 356 isolated tests. In an isolated GNOME gsettings
simulation with substituted systemctl/xrandr commands, seeded offline quote
caches and software Qt, clean installation of beta.5, update from the published
beta.4 archive preserving configuration, wallpaper backup and quote cache, and
uninstall with exact wallpaper restore all passed.

Static Landscape frames were rendered offscreen in software Qt with bundled
Core 0.1.6 at fixed winter-night, full-moon, twilight-moon and day-control
times. All four frames activated the Landscape scene and produced valid,
non-empty static images. Compared with Core 0.1.5 at the same settings, the
night and twilight frames changed in the expected moonlit terrain and cloud
areas, while the day-control frame had zero changed pixels.

Live desktop checks for beta.5 have not been performed yet. The Core 0.1.6
Landscape changes were visually confirmed on physical hardware during Core
acceptance and used in other Coinpaper editions; that does not replace a Lite
live desktop check.

### Earlier versions

- **Beta.4, isolation only.** Published with Core 0.1.5; verified in isolation
  with clean install, update from beta.3 preserving settings, wallpaper backup
  and quote cache, and uninstall with wallpaper restore. It was not checked on
  a physical desktop.
- **Linux Mint MATE, one monitor (beta.3).** Updating from beta.2 to beta.3
  passed all 15 checks. Settings, the wallpaper backup and the managed virtual
  environment were preserved; diagnostics and offline refresh passed. Uninstall
  with `--purge` restored the exact wallpaper setting and kept the virtual
  environment.
- **Linux Mint XFCE, one monitor (beta.3).** Fresh installation, timer setup,
  diagnostics in English and Russian, offline refresh, unit regeneration and
  uninstall succeeded; the tester visually confirmed that the original
  wallpaper returned. The automated run recorded FAIL because its test kit
  rejected systemd exit code 4 with `inactive` after the timer unit was
  removed, and stopped before comparing XFCE properties and retained files.
  The corrected test kit was verified in isolation, and the MATE run above
  used it.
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
- Beta.1 and beta.2 in isolation: clean install, update preserving settings,
  cache and backup, and uninstall with wallpaper restore. Earlier archives were
  also verified against their pinned Core revisions with `delivery.py`.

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
- No separate core installation is needed; Coinpaper Core v0.1.6 is bundled.

## Installation

1. Download `coinpaper-lite-0.1.0-beta.5.zip` and `SHA256SUMS`; verify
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

To update from 0.1.0-beta.4 or an earlier version, extract the new archive and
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
- Beta.5 has been verified in isolation only; live desktop checks for beta.5
  have not been performed yet. Beta.4 was also verified in isolation only.
  Beta.3 desktop checks covered Linux Mint XFCE and MATE with one monitor.
  Cinnamon, GNOME and LXQt results apply to earlier versions.
- Clock-skew behavior was tested in isolation, not with a live system-clock
  shift; the southern-hemisphere Landscape orientation was checked offscreen,
  not on a physical desktop. Scaling, sleep, reboot, multi-monitor and the full
  MATE manual checklist were not repeated for every desktop. On XFCE,
  the tester accepted the default No at the `--remove-venv` prompt.
  Confirmed deletion of the virtual environment was tested only in isolation.
- Performance figures in README were measured with the earlier Core v0.1.3
  bundle and have not been re-measured for Core v0.1.4, Core v0.1.5 or
  Core v0.1.6.
- An existing wallpaper backup belongs to the desktop that created it. Restore
  the wallpaper in the original desktop session before switching desktops.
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
