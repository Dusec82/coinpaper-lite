# Coinpaper Lite · 0.1.0-beta.2

[Русский](README.ru.md) · [Changes since beta.1](CHANGELOG.md) · [Bundled core](coinpaper_lite/core/origin.json) · [Credits](coinpaper_lite/core/ORIGIN.md)

Periodic static wallpapers for GNOME, XFCE, Cinnamon, MATE and LXQt. A user
timer renders one frame with the shared Coinpaper Core scenes and replaces the
desktop background. Scene, asset, range, city and timing are changed manually
in a PySide6 settings window or from the CLI; there is no automatic scene
rotation. No resident process or animated renderer is left behind.

This is the second public beta release (0.1.0-beta.2), with bundled Coinpaper
Core v0.1.3. Compared with beta.1, it adds the southern-hemisphere Landscape
orientation and a localized system-clock hint; the settings window, installer
and desktop adapters are unchanged. Beta.1 and beta.2 were verified in
isolation. Desktop adapters have also been tested with real gsettings via the
keyfile backend and with simulated XFCE and LXQt commands. Hardware checks were
made on alpha.12 only in Linux Mint XFCE and MATE; earlier Lite versions were
tested in live sessions on Linux Mint Cinnamon, Ubuntu GNOME Wayland and
Lubuntu LXQt. On MATE the user also confirmed that the exchange label is visible
above the bottom panel. Remaining limitations are listed in [limits and
testing](#limits-and-testing).

## Requirements

- On `x86_64`, Coinpaper Lite requires **x86-64-v2** or higher.
  CPUs limited to x86-64-v1 are unsupported.
- Linux, Python 3 with SQLite and TLS, PySide6 with Qt Quick, Shapes and
  Effects, a working offscreen OpenGL context, and system time zone data.
  Tested with Python 3.14.10 and Qt/PySide6 6.12.1. Adwaita Sans and
  JetBrainsMono Nerd Font match the reference typography.
- GNOME, Cinnamon or MATE: `gsettings` and the desktop's background schema.
- XFCE: `xfconf-query` and `xrandr`; existing `/backdrop/.../last-image`
  properties are updated and missing properties for active monitors are created.
- LXQt: `pcmanfm-qt` and a running LXQt session for live wallpaper updates.
- systemd user units for automatic refreshes. `coinpaper-lite apply` can also
  be called from cron or any other scheduler.
- The installer can create a user virtualenv and install PySide6 6.12.1
  without touching system packages. `python3-venv` must be available.
- No separate core installation is needed; the pinned Core v0.1.3 is bundled.

## Install and update

Extract `coinpaper-lite-0.1.0-beta.2.zip` and run as your desktop user:

```sh
./install.sh
```

`install.sh` is the one-command installer. It uses the current Python when it
already imports PySide6; otherwise it creates
`$XDG_DATA_HOME/coinpaper-lite-venv` and installs PySide6 6.12.1 there. It
then copies the application to `$XDG_DATA_HOME/coinpaper-lite` (default
`~/.local/share/coinpaper-lite`), links `~/.local/bin/coinpaper-lite`, creates
a configuration with the detected desktop and `xrandr` resolution when none
exists, renders and applies the first wallpaper (saving the backup first), and
enables `coinpaper-lite.timer`. It also installs the
`coinpaper-lite-settings.desktop` launcher into
`$XDG_DATA_HOME/applications` so the settings window opens from the desktop
menu.

The installer links `~/.local/bin/coinpaper-lite`. Some desktop sessions (for
example Linux Mint Xfce) do not include `~/.local/bin` in `PATH`. In that case
call `~/.local/bin/coinpaper-lite ...` by its full path or add `~/.local/bin`
to `PATH`; the installer prints a reminder when the directory is missing from
`PATH`.

The lower-level `python3 install.py` supports the same steps through options:
`--auto-config`, `--apply`, `--enable`, `--setup-venv`, `--venv-dir PATH`,
`--python PATH`, and `--force`. It writes `coinpaper-lite.service` and
`coinpaper-lite.timer` to `$XDG_CONFIG_HOME/systemd/user`.

Open the settings window from the application menu or with
`coinpaper-lite settings`. It selects scene, asset, range, city, width, height,
interval, desktop and interface language (Russian or English). The city field
is enabled only for the Landscape scene; its saved value is preserved while
another scene is selected. **Save and apply** validates the exact city name or
alias and stores its canonical name,
writes `config.json` and the systemd units atomically with rollback on error,
enables and restarts the timer, and immediately renders and sets the new
wallpaper in a background thread so the window stays responsive. The same
fields remain available from the CLI with `coinpaper-lite init --scene
Landscape --symbol BTC --period 24H --city Moscow --width 1920 --height 1080
--interval 5`; after a manual CLI edit run `install.py --units-only` followed
by `systemctl --user daemon-reload` and `systemctl --user restart
coinpaper-lite.timer` if the interval changed. To update Lite, extract the new
archive and run `./install.sh` or `python3 install.py` again; the
configuration, saved wallpaper backup and virtualenv are preserved.

## Automatic installation and risks

`./uninstall.sh` or `coinpaper-lite uninstall` restores the wallpaper saved
before the first apply, disables and removes the user timer and units, removes
the application, link and desktop launcher. The installer-managed virtualenv is
kept by default: its path and disk usage are printed. `--keep-venv` is accepted
for compatibility and also preserves it. `--purge` removes configuration, state
and quote cache but does not remove the virtualenv. Only explicit `--remove-venv`
removes it after a warning and user confirmation; it checks the installer marker,
an absolute canonical path without symlinks, and protects home and system
directories. On any doubt the virtualenv is kept with the reason. Combining
`--keep-venv` and `--remove-venv` is an error.

The scripts never call `sudo` and do not modify system packages, root files or
system units. They write only below the user's home/XDG directories, the user
systemd directory and the desktop's wallpaper settings. If `python3-venv` is
missing, installation stops with the `sudo apt install python3-venv` hint.
Network access is needed only to install the pinned PySide6 wheel into the
virtualenv (typically several hundred MiB of disk space); an existing system
PySide6 or `--python` avoids the download.

Main risks and safeguards: the first apply changes the desktop wallpaper, but
the previous value is saved in `backup.json` and restored by `restore` or
uninstall; if restoring fails, uninstall stops and keeps the application and
backup. The installer refuses to overwrite an unrelated
`~/.local/bin/coinpaper-lite` unless `--force` is used, and does not remove the
virtualenv unless `--remove-venv` is confirmed and all safety checks pass. The timer runs as a
short user process every interval (about 0.2–1% of one core on average and
around 170–180 MiB peak RSS during a cycle, Aurora heavier); it does not stay
resident between runs. One image is applied to all monitors.

## Commands

| Command | Action |
|---|---|
| `init [--scene ... --width ...]` | Create or update the configuration. Without options an existing file is an error; `--force` resets unspecified options to defaults. |
| `apply [--offline] [--json]` | Refresh the quote, render one frame, save the backup on first use and set the wallpaper. |
| `render [--output FILE] [--offline]` | Render one PNG without touching the desktop. |
| `restore` | Restore the wallpaper saved before the first `apply` and remove the backup. |
| `status [--json]` | Show configuration, detected desktop, backup, last frame and cache files. |
| `stats [--json]` | Summarize cycle timings, CPU, peak RSS and estimated average CPU. |
| `units [--launcher PATH]` | Write the systemd user service and timer from the configuration. |
| `settings` | Open the PySide6 settings window; changes apply manually on save. |
| `uninstall [--keep-venv \| --remove-venv] [--purge]` | Restore the wallpaper and remove the installed application; keep the virtualenv by default (`--remove-venv` asks for confirmation, `--purge` does not remove it). |

Cycle options can be changed in the settings window, through `init` or by
editing `config.json`. There is no automatic rotation between scenes or
presets. Valid scenes are Aurora, Landscape, Zen, Terminal and
Blueprint; assets BTC, ETH and SOL; ranges 1H, 24H, 7D and 30D. Width and
height are output pixels from 320 to 7680 and the frame area must not exceed
`7680×4320` pixels. The interval is 1 to 1440 minutes,
with a default of 5. `desktop` is `auto` or one of `gnome`, `cinnamon`, `mate`,
`xfce` and `lxqt`. An unknown city is reported as an error.

## How a cycle works

1. A non-blocking lock in the state directory prevents overlapping timer runs.
2. Coinpaper Core requests the selected pair from Coinbase, then Kraken or
   Bitstamp on failure. After 5 minutes without reported trading volume it
   tries the next exchange. `--offline` or a failed refresh falls back to the
   last valid cache snapshot. Without a usable snapshot the previous wallpaper
   is left unchanged and the error is logged. If every exchange fails and at
   least two exchange clocks agree within 60 seconds while differing from the
   computer clock by at least five minutes, Lite shows a localized hint to
   check the computer date and time. A usable cached snapshot is still used
   instead of the hint, `--offline` does not access the network, and live
   refreshes resume automatically after the clock is corrected.
3. The core Qt Quick scene renders a single static frame (`motion: false`) at
   the configured size in an offscreen Qt window. The city comes from the
   offline index. Landscape faces south in northern cities and north south of
   the equator, where the Sun rises on the right. Data older than 15 minutes
   is marked as stale by the scene.
   The exchange label sits 7.5% of the frame height above the bottom edge
   to leave room for a desktop panel. Match the frame and screen aspect ratios
   to avoid cropping.
4. The PNG is written atomically to `$XDG_STATE_HOME/coinpaper-lite/current.png`
   (default `~/.local/state/coinpaper-lite/current.png`).
5. Before the first apply, the adapter snapshots the previous wallpaper into
   `backup.json`. Later cycles keep that snapshot; XFCE only appends entries
   for monitors that appear later, without overwriting existing entries.
6. The desktop adapter sets the new image. On error the backup is kept so
   `restore` can still be repeated.
7. One JSON line is appended to `stats.jsonl` with render time, total time,
   process CPU, peak RSS, quote source, image hash and status. At 1 MiB the file
   is rotated to `stats.jsonl.1` (one previous file is kept).

Configuration lives in `$XDG_CONFIG_HOME/coinpaper-lite/config.json`, state
and measurements in `$XDG_STATE_HOME/coinpaper-lite`, and quote caches in
`$XDG_CACHE_HOME/coinpaper-lite`. All of them remain after removing the
application.

An existing `backup.json` belongs to the desktop that captured it. If the
configured adapter, or the session detected for `desktop=auto`, changes, the
cycle stops with an error before rendering and leaves the backup untouched so
the original wallpaper settings are not lost. Restore the wallpaper in the
original desktop session first, then run the cycle in the new desktop.

## Desktops

| Desktop | Change | Saved for restore |
|---|---|---|
| GNOME | `org.gnome.desktop.background` `picture-uri` and, when present, `picture-uri-dark` | Previous raw values of both keys |
| Cinnamon | `org.cinnamon.desktop.background` `picture-uri` | Previous value |
| MATE | `org.mate.background` `picture-filename` | Previous value |
| XFCE | Every existing `/backdrop/.../last-image` property, plus a property for each active monitor from `xrandr --listmonitors` that has none, with `image-style` set to zoomed (5), creating missing properties; when the path is unchanged, the property is reset to an empty string first so xfdesktop reloads the overwritten image | Previous image path and style for each property; properties that did not exist before are removed on restore; when a monitor appears later, its existing values or absence are added to `backup.json` before the next apply |
| LXQt | `pcmanfm-qt --set-wallpaper=FILE` | Wallpaper-related `[Desktop]` keys (`Wallpaper`, `WallpaperMode`, ...); other settings changed by the user are preserved. If `settings.conf` was initially absent, its absence is restored when no other user settings remain; restore notifies the running desktop through `pcmanfm-qt` |

The same image is used for every monitor. Per-screen scenes and images are
not part of this preliminary version. `detect_desktop` reads
`XDG_CURRENT_DESKTOP`, `XDG_SESSION_DESKTOP` and `DESKTOP_SESSION`. The service
unit does not freeze a desktop: with `desktop=auto` it resolves the active
session environment on every run. If the systemd user manager does not pass
the graphical session variables, set `desktop` explicitly.

## Uninstall and restore

```sh
~/.local/bin/coinpaper-lite restore
./uninstall.sh
```

`uninstall.sh`, `python3 install.py --uninstall` and
`~/.local/bin/coinpaper-lite uninstall` all restore the previous wallpaper when
a backup exists, disable the timer when systemctl is available, and remove the
installed application, link and unit files. The installer-managed virtualenv is
kept by default and its path and size are reported; `--keep-venv` is accepted
for compatibility. `--purge` also removes configuration, state and quote cache
but never the virtualenv. `--remove-venv` removes it only after a warning and
explicit confirmation, and only if it has the installer marker, a safe
canonical absolute path without symlinks, and is not a home or system
directory; otherwise it is kept with the reason.
If `coinpaper-lite` is reported as `command not found`, the application is
usually installed but `~/.local/bin` is not in `PATH`: use
`~/.local/bin/coinpaper-lite uninstall` or `./uninstall.sh` from the extracted
archive. Configuration, cache and measurements stay in place unless `--purge`
is passed. If restoring fails, the application files are kept so the backup
is not lost. `--no-systemctl` skips systemctl calls and `--keep-venv` keeps the
virtualenv.

## Limits and testing

Hardware and live verification results are summarized below. Only alpha.12 has
new live coverage in this cycle: Linux Mint XFCE (including the alpha.12 short
check) and Linux Mint MATE. Earlier Lite versions cover Cinnamon, GNOME and
LXQt. Beta.1 and beta.2 were verified in isolation, not in new hardware runs.
"Short check" refers to the automated alpha.12 hardware kit; it does not replace
the manual scenarios listed in the last column.

| Environment | Lite versions | Verified live scenarios | Remaining limits |
|---|---|---|---|
| Linux Mint 22.3, Cinnamon, X11, 1920×1080 | alpha.2, alpha.4, alpha.5 → alpha.6 | Fresh install with a managed virtualenv and PySide6 6.12.1, live Coinbase cycles and timer, update preserving configuration, backup and virtualenv, settings window opened from the menu (alpha.4/alpha.5), uninstall and wallpaper restore | alpha.12 was not run live; scaling, sleep, reboot and a second monitor were not tested |
| Ubuntu 26.10, GNOME, Wayland, 3072×1728 | alpha.5 → alpha.6 | Install with an existing virtualenv, update preserving configuration, backup and virtualenv, live Coinbase timer cycle, uninstall and system wallpaper restore | alpha.12 was not run live; scaling, sleep, reboot and a second monitor were not tested |
| Linux Mint, XFCE, X11, 1920×1080 | alpha.7, alpha.10, alpha.11, alpha.12 | alpha.7: installation, timer, visual check and restore. alpha.10: two active monitors from installation, sleep and reboot. alpha.11: eDP-1 with HDMI-3 hotplug and return, settings window, XRandR transform scaling, sleep and reboot (48 PASS, 1 accepted exception for a pre-existing `current.png` path on another property). alpha.12: short check of update alpha.11 → alpha.12, all scenes, timer, uninstall and restore (35 PASS) | The alpha.12 short check used one monitor and did not repeat scaling, sleep or reboot; an earlier alpha.10 hotplug attempt failed before fixes |
| Linux Mint, MATE, 1920×1080 | alpha.7; alpha.12 | alpha.12 short check: fresh install with managed virtualenv and PySide6 6.12.1, saved `picture-filename` backup, all five scenes with live Coinbase, timer cycle, uninstall preserving virtualenv, configuration and measurements, wallpaper restore (27 PASS); user confirmed that the exchange label is visible above the bottom panel | Update from alpha.11 was not run live in MATE; the manual checklist items (settings window, scaling, sleep, reboot, second monitor) were not covered by the short check |
| Lubuntu 26.04.1 LTS, LXQt, X11, 1920×1080 | alpha.9 | QEMU/KVM: install, live Coinbase timer, wallpaper restore. Physical laptop: install with managed virtualenv, live timer, visible label above the panel, uninstall and system wallpaper restore (37 and 38 PASS) | alpha.12 was not run live; scaling, sleep, reboot and a second monitor were not tested |

- Only one frame is rendered per cycle. Idle CPU and RAM are zero between
  runs; each timer run starts a short Python and Qt process.
- A failed quote refresh keeps the last valid frame workflow and marks it
  stale after 15 minutes. A failed render keeps the previous wallpaper file.
- The application was measured on the development laptop with cached synthetic
  quotes in fresh processes. A 1280×720 Landscape cycle averaged 0.99 s wall
  clock, 0.76 s CPU including interpreter startup and 166 MiB peak RSS; at a
  5-minute interval that is about 0.25% of one logical core. At 1920×1080
  Landscape averaged 1.36 s and 174 MiB (0.42% average CPU). Aurora is the
  heaviest scene: about 3.5 s and 176 MiB at 1920×1080. A live Coinbase
  refresh added about half a second to the wall time. Zen, Terminal and
  Blueprint stayed near 0.6 s CPU at 1920×1080.
- Tests cover configuration, desktop detection, GNOME/Cinnamon/MATE gsettings
  via a temporary keyfile database, simulated multi-backdrop XFCE including
  monitors connected after the backup, LXQt, single-frame rendering, stale
  frames, locking, backup/restore, CLI, install and core delivery, extended
  script helpers, clock-skew hints with cache and offline recovery,
  southern-hemisphere Landscape orientation, plus the settings window offscreen
  and the settings/apply path. Live sessions and short checks are summarized in
  the table above; scaling, sleep, reboot and physical-monitor scenarios were
  tested only on XFCE. Alpha.12 was not run live on Cinnamon, GNOME or LXQt,
  and beta.1 and beta.2 were not run live on any desktop; they were verified in
  isolation.
- Requests send only the instrument, interval and time bounds to public
  exchanges. No credentials are used. City lookup is local.

## Development

```sh
python3 -B delivery.py ../coinpaper-core
python3 -B build.py ../coinpaper-core
python3 -B -m unittest discover -s tests -v
python3 -B -m unittest tests.test_cinnamon -v
```

Double-click `run-tests.sh` or `run-tests.desktop` to run the complete suite.
The script locates the isolated test environment itself and writes the report
to `test-report.log`. The report lists the Lite and Core versions, the tested
commit, the sandbox mechanism, the duration and the PASS/FAIL/ERROR/SKIP
totals. Exit codes are 0 for PASS, 1 for FAIL and 2 for INCOMPLETE (skipped
checks). When `../coinpaper-core` is present, it is mounted read-only inside
the sandbox for the Core delivery tests.

### Short live checks for alpha.12

Portable hardware-check kits are built with `python3 -B build-alpha12-kits.py`
after the final alpha.12 archive exists. They remain historical check materials
for the preserved alpha.12 archives and are not rebuilt for beta.1 or beta.2.

The XFCE kit `dist/Coinpaper-Lite-XFCE-alpha12-Test.zip` is intended for the
short Linux Mint XFCE check and contains:

- `coinpaper-lite-0.1.0-alpha.12.zip` — the application archive under test;
- `coinpaper-lite-0.1.0-alpha.11.zip` — the preserved alpha.11 baseline archive;
- `xfce-alpha12-check.py` — the short check script;
- `SHA256SUMS` — checksums of the kit files;
- `README.ru.md` — the instruction from `README.xfce-alpha12-check.ru.md`.

The XFCE script checks update from alpha.11, preservation of user settings and
`backup.json`, changing every scene, asset and period, timer operation,
uninstall, default virtualenv preservation and restoration of the original
wallpapers. It passed 35 checks on Linux Mint XFCE (1920×1080); multi-monitor,
scaling, sleep and reboot tests are not included in the short kit.

Before running, remove an installed Lite with
`~/.local/bin/coinpaper-lite uninstall`, unpack the kit, verify
`sha256sum -c SHA256SUMS`, and in an XFCE session run:

```sh
python3 -B xfce-alpha12-check.py
```

The script finds the archives next to itself and writes the log to
`~/coinpaper-lite-xfce-alpha12-check.log`. See
`README.xfce-alpha12-check.ru.md` for the detailed sequence.

The MATE kit `dist/Coinpaper-Lite-MATE-alpha12-Test.zip` is intended for the
short Linux Mint MATE check and contains:

- `coinpaper-lite-0.1.0-alpha.12.zip` — the application archive under test;
- `mate-alpha12-check.py` — the short check script;
- `README.ru.md` — the instruction from `README.mate-alpha12-check.ru.md`;
- `CHECKLIST.ru.md` — the additional manual
  [MATE-CHECKLIST.ru.md](MATE-CHECKLIST.ru.md);
- `SHA256SUMS` — checksums of the kit files.

The MATE script checks fresh installation with a managed virtualenv, the saved
`picture-filename` backup, all five scenes, timer operation, uninstall,
default virtualenv preservation and restoration of the original wallpaper. It
passed 27 checks on Linux Mint MATE (1920×1080); the user also confirmed that
the exchange label is visible above the bottom panel. The settings window
checklist and scaling, sleep, reboot and second-monitor scenarios remain
manual. In a MATE session, with the same checksum and cleanup preparation, run
`python3 -B mate-alpha12-check.py`; the script finds the archive next to itself
and writes `~/coinpaper-lite-mate-alpha12-check.log`. See
`README.mate-alpha12-check.ru.md` for the detailed sequence.

The verified alpha.12 application archive and the XFCE and MATE kits are kept
unchanged with their `SHA256SUMS` in `dist/verified-alpha12/`.
The verified beta.1 application archive and its `SHA256SUMS` are kept unchanged
in `dist/verified-beta.1/`.

`delivery.py` checks [core.lock](core.lock), the file list and every blob
against the tagged Git objects of `coinpaper-core`. It verifies provenance
rather than trusting the vendored hashes. For an intentional update or
rollback, append `--update TAG FULL_COMMIT_SHA` (both tags must exist), then
rebuild and retest. New upstream file lists need explicit review. `build.py`
writes a deterministic ZIP into `dist`. The Lite package version changes
separately in `coinpaper_lite/__init__.py` and the two README headings.
