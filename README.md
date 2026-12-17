# Coinpaper Lite · 0.1.0-alpha.1

[Русский](README.ru.md) · [Bundled core](coinpaper_lite/core/origin.json) · [Credits](coinpaper_lite/core/ORIGIN.md)

Periodic static wallpapers for GNOME, XFCE, Cinnamon, MATE and LXQt. A user
timer renders one frame with the shared Coinpaper Core scenes and replaces the
desktop background. No resident process or animated renderer is left behind.

This is a local alpha build. Desktop adapters have been tested with real
gsettings via the keyfile backend and with simulated XFCE and LXQt commands.
Live sessions of all five desktops still need manual verification; see
[limits](#limits-and-testing).

## Requirements

- Linux, Python 3 with SQLite and TLS, PySide6 with Qt Quick, Shapes and
  Effects, a working offscreen OpenGL context, and system time zone data.
  Tested with Python 3.14.10 and Qt/PySide6 6.12.1. Adwaita Sans and
  JetBrainsMono Nerd Font match the reference typography.
- GNOME, Cinnamon or MATE: `gsettings` and the desktop's background schema.
- XFCE: `xfconf-query` and at least one `/backdrop/.../last-image` property.
- LXQt: `pcmanfm-qt` and a running LXQt session for live wallpaper updates.
- systemd user units for automatic refreshes. `coinpaper-lite apply` can also
  be called from cron or any other scheduler.
- No separate core installation is needed; the pinned core is bundled.

## Install and update

Extract `coinpaper-lite-0.1.0-alpha.1.zip` and run as your desktop user:

```sh
python3 install.py
coinpaper-lite init --scene Landscape --symbol BTC --period 24H \
  --city Moscow --width 1920 --height 1080 --interval 5
coinpaper-lite apply
systemctl --user daemon-reload
systemctl --user enable --now coinpaper-lite.timer
```

`install.py` copies the application to `$XDG_DATA_HOME/coinpaper-lite`
(default `~/.local/share/coinpaper-lite`), links `~/.local/bin/coinpaper-lite`,
writes a default configuration if none exists, and creates
`coinpaper-lite.service` and `coinpaper-lite.timer` in
`$XDG_CONFIG_HOME/systemd/user`. Pass `--enable` to enable the timer during
installation. The first `apply` saves the current wallpaper before replacing
it.

To change the interval, edit `~/.config/coinpaper-lite/config.json` and run
`python3 install.py --units-only`, then `systemctl --user daemon-reload` and
`systemctl --user restart coinpaper-lite.timer`. To update Lite, extract the
new archive and run `python3 install.py` again; the configuration and saved
wallpaper backup are preserved.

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

Cycle options can only be changed through `init --force` or by editing
`config.json`. Valid scenes are Aurora, Landscape, Zen, Terminal and
Blueprint; assets BTC, ETH and SOL; ranges 1H, 24H, 7D and 30D. Width and
height are output pixels from 320 to 7680. The interval is 1 to 1440 minutes,
with a default of 5. `desktop` is `auto` or one of `gnome`, `cinnamon`, `mate`,
`xfce` and `lxqt`. An unknown city is reported as an error.

## How a cycle works

1. A non-blocking lock in the state directory prevents overlapping timer runs.
2. Coinpaper Core requests the selected pair from Coinbase, then Kraken or
   Bitstamp on failure. `--offline` or a failed refresh falls back to the last
   valid cache snapshot. Without a usable snapshot the previous wallpaper is
   left unchanged and the error is logged.
3. The core Qt Quick scene renders a single static frame (`motion: false`) at
   the configured size in an offscreen Qt window. The city comes from the
   offline index. Data older than 15 minutes is marked as stale by the scene.
4. The PNG is written atomically to `$XDG_STATE_HOME/coinpaper-lite/current.png`
   (default `~/.local/state/coinpaper-lite/current.png`).
5. Before the first apply, the adapter snapshots the previous wallpaper into
   `backup.json`. Later cycles never overwrite that snapshot.
6. The desktop adapter sets the new image. On error the backup is kept so
   `restore` can still be repeated.
7. One JSON line is appended to `stats.jsonl` with render time, total time,
   process CPU, peak RSS, quote source, image hash and status.

Configuration lives in `$XDG_CONFIG_HOME/coinpaper-lite/config.json`, state
and measurements in `$XDG_STATE_HOME/coinpaper-lite`, and quote caches in
`$XDG_CACHE_HOME/coinpaper-lite`. All of them remain after removing the
application.

## Desktops

| Desktop | Change | Saved for restore |
|---|---|---|
| GNOME | `org.gnome.desktop.background` `picture-uri` and, when present, `picture-uri-dark` | Previous raw values of both keys |
| Cinnamon | `org.cinnamon.desktop.background` `picture-uri` | Previous value |
| MATE | `org.mate.background` `picture-filename` | Previous value |
| XFCE | Every `/backdrop/.../last-image` property, plus `image-style` set to zoomed (5) | Previous image path and style for each property; a missing style is removed on restore |
| LXQt | `pcmanfm-qt --set-wallpaper=FILE` | The whole `pcmanfm-qt/lxqt/settings.conf` file; restore writes it back and notifies the running desktop |

The same image is used for every monitor. Per-screen scenes and images are
not part of this preliminary version. `detect_desktop` reads
`XDG_CURRENT_DESKTOP`, `XDG_SESSION_DESKTOP` and `DESKTOP_SESSION`. The service
unit records the detected desktop in its environment because the systemd user
manager does not always inherit the graphical session variables.

## Uninstall and restore

```sh
coinpaper-lite restore
python3 install.py --uninstall
```

`install.py --uninstall` also restores the previous wallpaper when a backup
exists, disables the timer when systemctl is available, and removes the
installed application, link and unit files. Configuration, cache and
measurements stay in place. If restoring fails, the application files are
kept so the backup is not lost. `--no-systemctl` skips systemctl calls.

## Limits and testing

- Only one frame is rendered per cycle. Idle CPU and RAM are zero between
  runs; each timer run starts a short Python and Qt process.
- A failed quote refresh keeps the last valid frame workflow and marks it
  stale after 15 minutes. A failed render keeps the previous wallpaper file.
- The alpha was measured on the development laptop with cached synthetic
  quotes in fresh processes. A 1280×720 Landscape cycle averaged 0.99 s wall
  clock, 0.76 s CPU including interpreter startup and 166 MiB peak RSS; at a
  5-minute interval that is about 0.25% of one logical core. At 1920×1080
  Landscape averaged 1.36 s and 174 MiB (0.42% average CPU). Aurora is the
  heaviest scene: about 3.5 s and 176 MiB at 1920×1080. A live Coinbase
  refresh added about half a second to the wall time. Zen, Terminal and
  Blueprint stayed near 0.6 s CPU at 1920×1080.
- Tests cover configuration, desktop detection, GNOME/Cinnamon/MATE gsettings
  via a temporary keyfile database, simulated multi-backdrop XFCE and LXQt,
  single-frame rendering, stale frames, locking, backup/restore, CLI, install
  and core delivery. Actual desktop sessions, login/session shutdown, physical
  monitors and login-time startup still require manual checks on each desktop.
- Requests send only the instrument, interval and time bounds to public
  exchanges. No credentials are used. City lookup is local.

## Development

```sh
python3 -B delivery.py ../coinpaper-core
python3 -B build.py ../coinpaper-core
python3 -B -m unittest discover -s tests -v
```

`delivery.py` checks [core.lock](core.lock), the file list and every blob
against the tagged Git objects of `coinpaper-core`. It verifies provenance
rather than trusting the vendored hashes. For an intentional update or
rollback, append `--update TAG FULL_COMMIT_SHA` (both tags must exist), then
rebuild and retest. New upstream file lists need explicit review. `build.py`
writes a deterministic ZIP into `dist`. The Lite package version changes
separately in `coinpaper_lite/__init__.py` and the two README headings.
