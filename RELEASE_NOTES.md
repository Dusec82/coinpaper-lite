# Coinpaper Lite 0.1.0-beta.2 — second public beta release

Coinpaper Lite is a periodic static wallpaper updater for GNOME, XFCE, Cinnamon,
MATE and LXQt. A systemd user timer fetches Coinbase data (with Kraken and
Bitstamp fallbacks), renders one frame with the bundled Coinpaper Core v0.1.3
and replaces the desktop wallpaper. Scenes, assets, ranges, city, size, desktop
and interval are changed manually in the PySide6 settings window or from the
CLI; there is no automatic scene rotation.

This is the second public beta release. It bundles Coinpaper Core v0.1.3 and
adds a localized English/Russian hint when exchange clocks indicate that the
computer clock is wrong, plus the southern-hemisphere Landscape orientation
from the bundled core. The settings window, installer and desktop adapter
behavior remain unchanged from 0.1.0-beta.1.

## What is included

- Five scenes: Aurora, Landscape, Zen, Terminal and Blueprint; assets BTC, ETH
  and SOL; ranges 1H, 24H, 7D and 30D.
- A Russian/English PySide6 settings window and a desktop menu launcher. No
  process stays resident between timer runs.
- Installation into the user account without `sudo`: an optional user
  virtualenv with PySide6 6.12.1, desktop and resolution detection, a settings
  launcher and systemd user service/timer units.
- Saving the previous wallpaper settings and restoring them on `restore` or
  uninstall. Uninstall keeps the installer-managed virtualenv by default and
  prints its path and size; only explicit, confirmed `--remove-venv` removes
  it, and `--purge` removes configuration, state and cache but not the
  virtualenv.
- Atomic application updates with rollback, symlink-safe file handling,
  cycle statistics and isolated tests.
- Southern-hemisphere Landscape orientation: for cities south of the equator
  the view faces north and the Sun rises on the right.
- A localized English/Russian hint to check the computer date and time when
  every exchange fails and at least two consistent exchange clocks differ
  from the computer clock by five minutes or more. A usable cached quote is
  still preferred, `--offline` does not access the network, and live
  refreshes recover automatically after the clock is corrected.

## Verification

Hardware and live checks were performed on alpha.12 (Linux Mint XFCE and MATE)
and on earlier Lite versions (Cinnamon, GNOME and LXQt). Beta.1 and beta.2 were
verified only in isolation, not in live desktop hardware runs; beta.2 bundles
Core v0.1.3:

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

- Linux on `x86_64` with a CPU supporting **x86-64-v2** (SSE4.1, SSE4.2,
  POPCNT). x86-64-v1 CPUs are not supported.
- Python 3 with SQLite and TLS, PySide6 6.12.1 with Qt Quick, Shapes and
  Effects, a working offscreen rendering context, and system time zone data.
  `python3-venv` is needed if the installer creates a virtualenv.
- Desktop tools: `gsettings` for GNOME/Cinnamon/MATE, `xfconf-query` and
  `xrandr` for XFCE, or `pcmanfm-qt` for LXQt; systemd user units for
  automatic refreshes.
- Network access for the PySide6 download when no suitable Python/PySide6 is
  present, and for live quote requests. Cached quotes are used offline.

## Installation

1. Download `coinpaper-lite-0.1.0-beta.2.zip` and `SHA256SUMS`; verify
   `sha256sum -c SHA256SUMS`.
2. Extract the archive and run `./install.sh` as your desktop user. The
   installer applies the first wallpaper and enables the user timer.
3. Open **Coinpaper Lite Settings** from the application menu or run
   `~/.local/bin/coinpaper-lite settings`.

To update from 0.1.0-beta.1 or another beta, extract the newer archive and run
`./install.sh` again; configuration, the saved wallpaper backup, quote cache
and the virtualenv are preserved.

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
- Live alpha.12 coverage is limited to Linux Mint XFCE and MATE; earlier live
  sessions covered Cinnamon, GNOME and LXQt on earlier versions. Beta.1 and
  beta.2 were verified only in isolation and were not run in live desktop
  sessions. Clock-skew behavior was tested in isolation, not with a live
  system-clock shift; the southern-hemisphere Landscape orientation was checked
  offscreen, not on a physical desktop. Scaling, sleep, reboot, multi-monitor
  and the full MATE manual checklist were not repeated for every desktop, and
  `--remove-venv` was not run live.
- An existing wallpaper backup belongs to the desktop that created it. Restore
  the wallpaper in the original desktop session before switching desktops.
- Requests send only the instrument, interval and time bounds to public
  exchanges; no credentials are used, and city lookup is local.
- The bundled Core is pinned to v0.1.3.
