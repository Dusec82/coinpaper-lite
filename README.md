# Coinpaper Lite · 0.1.0

[Русский](README.ru.md) · [Changes since beta.5](CHANGELOG.md) · [Privacy](PRIVACY.md) · [Security](SECURITY.md) · [Bundled core](coinpaper_lite/core/origin.json) · [Credits](coinpaper_lite/core/ORIGIN.md)

Periodic static wallpapers for GNOME, XFCE, Cinnamon, MATE and LXQt. A user
timer renders one frame with the shared Coinpaper Core scenes and replaces the
desktop background. Scene, asset, range, city and timing are changed manually
in a PySide6 settings window or from the CLI; there is no automatic scene
rotation. No resident process or animated renderer is left behind.

Before installing, check the [requirements](#requirements) below.
Local data flows and the security model are described in
[PRIVACY.md](PRIVACY.md) and [SECURITY.md](SECURITY.md).

## Quick start (0.1.0)

The quick start below applies to the `0.1.0` archive. The previously published
`0.1.0-beta.5` archive remains available with Core v0.1.6; 0.1.0 adds no new
features relative to beta.5. See
[0.1.0 release and beta.5 history](#010-release-and-beta5-history).

Download `coinpaper-lite-0.1.0.zip` and `SHA256SUMS` from the
[v0.1.0 release](https://github.com/Dusec82/coinpaper-lite/releases/tag/v0.1.0)
(direct links:
[coinpaper-lite-0.1.0.zip](https://github.com/Dusec82/coinpaper-lite/releases/download/v0.1.0/coinpaper-lite-0.1.0.zip),
[SHA256SUMS](https://github.com/Dusec82/coinpaper-lite/releases/download/v0.1.0/SHA256SUMS)).
Put both files in one directory, for example `~/Downloads`, and verify the
archive **before extracting it**:

```sh
cd ~/Downloads
sha256sum -c SHA256SUMS
```

The check must print `coinpaper-lite-0.1.0.zip: OK`. Then extract the
archive and run the installer as your desktop user:

```sh
install_dir="$(mktemp -d "$HOME/coinpaper-lite.XXXXXX")" &&
unzip -q coinpaper-lite-0.1.0.zip -d "$install_dir" &&
cd "$install_dir" &&
./install.sh
```

The `&&` chain and a fresh directory ensure that if extraction fails,
`./install.sh` does not run from an older or partially extracted directory.

`./install.sh` is the recommended command for both installation and updates.
It does not use `sudo`: it installs the application into your user directories,
creates a user virtualenv and installs PySide6 6.12.1 only when the current
Python does not already provide exactly that version (this may download several
hundred MiB and needs network access), applies the first wallpaper after
saving the previous one, and enables `coinpaper-lite.timer`. The first apply
also uses the network for quotes.

Open **Coinpaper Lite Settings** from the application menu or run
`~/.local/bin/coinpaper-lite settings` (use the full path if `~/.local/bin` is
not in `PATH`).

## 0.1.0 release and beta.5 history

Coinpaper Lite 0.1.0 is the first stable release. It bundles Coinpaper Core
v0.1.6 (`155ed0278b6289bfc83183378c2a1c4f5e9f75db`) and adds no new features
relative to beta.5: application, installer, diagnostics, settings and uninstall
behavior are unchanged. The published `0.1.0-beta.5` archive remains unchanged
with Core v0.1.6.

On 30 December 2026 the 0.1.0 candidate passed the final live check on Linux
Mint XFCE X11 (`x86_64`, Python 3.14.4, one active monitor eDP-1 at
1920×1080): 17 PASS, 0 FAIL, 0 SKIP in 35 seconds. Only Linux Mint XFCE X11
has a completed 0.1.0 hardware check; the results for other desktops below are
historical and apply to the earlier Lite versions listed.

0.1.0 includes the complete beta.5 feature set:

- bundled Coinpaper Core v0.1.6 with the unchanged 27-file manifest: night
  Landscape scenes have brighter moonlit rock faces against distant slopes and
  mist, twilight contrast that follows the balance of sunlight and moonlight,
  and clouds that gently dim the covered part of the Moon; quote requests use
  `User-Agent: Coinpaper-Core/0.1.6`;
- read-only diagnostics, English/Russian localization for diagnostics, CLI
  help/errors, installer/update and uninstall/restore, unified installer/update
  summaries, structured rollback errors, stricter backup validation, and the
  uninstall/restore and managed-virtualenv protections documented below;
- bilingual [PRIVACY.md](PRIVACY.md), [PRIVACY.ru.md](PRIVACY.ru.md),
  [SECURITY.md](SECURITY.md) and [SECURITY.ru.md](SECURITY.ru.md).

## Install, update and remove commands

| Task | Command |
|---|---|
| Check environment before installing | Extract the archive and run `./install.sh --check` (add `--json` for JSON output) |
| Install | Verify `SHA256SUMS`, extract the archive, run `./install.sh` |
| Update | Verify `SHA256SUMS` of the new archive, extract it, run `./install.sh` again |
| Restore previous wallpaper only | `~/.local/bin/coinpaper-lite restore` (or `restore --json`) |
| Remove application and restore wallpaper | `~/.local/bin/coinpaper-lite uninstall` or `./uninstall.sh` |
| Remove application, settings, measurements and quote cache | `~/.local/bin/coinpaper-lite uninstall --purge` |
| Also remove the installer-managed virtualenv | `~/.local/bin/coinpaper-lite uninstall --purge --remove-venv` |

`./install.sh` is the recommended normal update path: configuration, the saved
wallpaper backup, quote cache and the managed virtualenv are preserved.
`python3 install.py` is the lower-level interface with explicit flags;
`./uninstall.sh` from the extracted archive accepts the same uninstall flags as
the installed command. `--purge` and `--remove-venv` are independent options;
combine them only when you want to remove both saved data and the managed
virtualenv.

The optional pre-install check `./install.sh --check` and the `doctor` command
are included in 0.1.0; see
[Installation and update details](#installation-and-update-details) and
[Environment diagnostics](#environment-diagnostics).

## What uninstall keeps and which wallpaper is restored

Uninstall stops the owned timer first, restores the previous wallpaper when a
backup exists, and then removes the owned systemd user units, the application,
link and desktop launcher. If restoring fails, the application and backup are
kept so the operation can be retried.

**Decide about removing the managed virtualenv before the application is
removed:** pass `--remove-venv` in the same uninstall command. Once the
application directory is removed, the installation metadata needed to remove
the managed virtualenv is gone, so a later uninstall cannot remove it.

`restore` only restores the wallpaper and removes the backup; it does not
uninstall the application. If an owned timer exists and `systemctl --user`
cannot stop it, uninstall aborts before restoring the wallpaper or removing
files; only explicit `--no-systemctl` skips those systemd calls and lets
uninstall proceed without stopping the timer.

- **Wallpaper restored:** the desktop wallpaper settings saved before the first
  Coinpaper Lite apply. Manual wallpaper changes made after the first apply are
  not stored as a new backup and are replaced by the original backup on
  `restore` or uninstall. If no backup exists, for example when the first apply
  never succeeded, uninstall leaves the current wallpaper unchanged. A backup
  belongs to the desktop session that created it; restore it in that session
  before switching desktops.
- **Kept by default:** configuration
  (`~/.config/coinpaper-lite/config.json`), state and measurements
  (`~/.local/state/coinpaper-lite`, including `current.png`; `backup.json` and
  `last.json` are removed after a successful restore), quote cache
  (`~/.cache/coinpaper-lite`), and the installer-managed virtualenv (usually
  `~/.local/share/coinpaper-lite-venv`; its path and size are printed).
  `--purge` removes configuration, state and quote cache but never the
  virtualenv.
- **When to choose `--remove-venv`:** only when you want to delete the
  installer-managed virtualenv and free the space used by PySide6 and its
  dependencies (typically several hundred MiB). It asks for explicit
  confirmation and performs safety checks; if the application used system
  Python and PySide6, no managed virtualenv exists. Without `--remove-venv`
  the virtualenv stays for a later reinstall or update. `--keep-venv` is
  accepted for compatibility and cannot be combined with `--remove-venv`.

## Requirements

- On `x86_64`, Coinpaper Lite requires **x86-64-v2** or higher: SSE3, SSSE3,
  SSE4.1, SSE4.2, POPCNT, CMPXCHG16B and LAHF/SAHF. CPUs limited to x86-64-v1
  are unsupported.
- Linux x86_64 with glibc 2.34 or newer, or Linux aarch64 with glibc 2.39 or
  newer for the official PySide6 6.12.1 wheels. Python 3.10 or newer is
  required; the official PySide6 6.12.1 wheels support CPython 3.10–3.15 with
  a GIL-enabled compatible ABI. PySide6 must provide Qt Quick, Shapes and
  Effects; SQLite, TLS, a working offscreen OpenGL context and system time
  zone data are also required. Tested with Python 3.14.10 and Qt/PySide6
  6.12.1. Live hardware verification of aarch64/ARM remains pending, so the
  diagnostics continue to report that architecture as `UNVERIFIED`. Adwaita
  Sans and JetBrainsMono Nerd Font match the reference typography.
- GNOME, Cinnamon or MATE: `gsettings` and the desktop's background schema.
- XFCE: `xfconf-query` and `xrandr`; existing `/backdrop/.../last-image`
  properties are updated and missing properties for active monitors are created.
- LXQt: `pcmanfm-qt` and a running LXQt session for live wallpaper updates.
- systemd user units for automatic refreshes. `coinpaper-lite apply` can also
  be called from cron or any other scheduler.
- The installer can create a user virtualenv and install PySide6 6.12.1
  without touching system packages. Creating a virtualenv requires
  `python3-venv` (or the distribution's equivalent); with the default options,
  if the current Python already provides PySide6 6.12.1, no virtualenv is
  created. Before a new virtualenv is created or pip is started, the
  interpreter that will run pip is checked against the official PySide6
  6.12.1 wheel requirements. Confirmed incompatibility stops with an
  explanation in English or Russian; uncertain information produces a
  warning. Ready system PySide6, explicit `--python` and a ready reused
  virtualenv are not blocked by these download requirements.
- No separate core installation is needed; the pinned Core v0.1.6 is bundled.

## Environment diagnostics

Coinpaper Lite 0.1.0 provides two read-only diagnostic commands:

- `./install.sh --check` (equivalent to `python3 install.py --check`) is the
  optional pre-install check. It checks
  the environment **before installation**. It does not install files, create a
  virtualenv, write configuration or systemd units, render/apply a wallpaper,
  or make exchange quote requests. It accepts `--json` and the
  interpreter/virtualenv selection options `--python PATH`, `--setup-venv` and
  `--venv-dir PATH`, so a planned Python or virtualenv can be checked without
  creating it. With `install.py`, `--json` is accepted only together with
  `--check`.
- `~/.local/bin/coinpaper-lite doctor` checks an **installed** copy (and
  diagnoses partial or damaged installations). If the application directory is
  absent, its `install` check is reported as `SKIP` while environment checks
  still run. It accepts `--json` and the same `--python`, `--setup-venv` and
  `--venv-dir` options; without an explicit selection, valid installation
  metadata selects the recorded interpreter and managed virtualenv. Use the
  full path if `~/.local/bin` is not in `PATH`.

Both commands inspect local state and run local read-only probes. Checks cover:
Linux and x86-64-v2 CPU features (when applicable); Python version plus
`sqlite3`, `ssl`, `zoneinfo`, `venv`/ensurepip/pip availability; pinned
PySide6 6.12.1 and an offscreen Qt Quick/Shapes/Effects probe; free disk space
and write access for application, virtualenv, configuration, state and cache
paths; desktop detection, desktop tools/schema and screen resolution
(`gsettings`, `xfconf-query`/`xrandr`, `pcmanfm-qt`/LXQt session);
configuration validity; user systemd availability and
timer state; and whether the installed bin directory is in `PATH`. The
pre-install check reports environment readiness; `doctor` additionally checks
the installed application directory, launcher, `install.json` metadata,
installed interpreter and managed virtualenv.

When the selected route requires pip to download PySide6 6.12.1, the report
also includes `pyside6.download` for the interpreter that will run pip (the
base Python before a new virtualenv is created, or the existing virtualenv
Python). It checks CPython 3.10–3.15 with a compatible `cp310-abi3` ABI,
Linux x86_64 with glibc 2.34 or newer, and Linux aarch64 with glibc 2.39 or
newer using the interpreter's pip platform tag. A pip platform tag such as
`linux_arm64` does not match official `aarch64` wheels, and the check does not
promise a wheel from the CPU name alone. Unknown libc, platform or ABI details
produce a warning. Pip sources are read from environment variables, standard
pip configuration files and the explicit target virtualenv's `pip.conf`
without relying on `VIRTUAL_ENV` or resolving a `bin/python3` symlink.
`PIP_CONFIG_FILE=/dev/null` disables all file configuration. An explicit
official PyPI index URL (`https://pypi.org/simple` with or without a trailing
slash, in the environment or `pip.conf`) is not an alternative source. A real
alternative source (an additional index, another `index-url`, or `find-links`)
downgrades a confirmed mismatch with official wheels to a warning because it
may provide a different package; configured values, URLs and secrets are never
printed or included in JSON. Ready installations, explicit `--python`
interpreters and reused
virtualenvs that already provide PySide6 6.12.1 do not get this download check.
No network or package-source checks are performed.

The check does not download packages or contact exchanges; reachability of
PyPI and exchange endpoints is tested only when installation or a live
`apply` actually performs those operations.

Text reports are localized: a valid configured `language` in `config.json`
takes priority over the locale (`ru*` selects Russian, otherwise English).
The report has sections `Required checks`, `Warnings`, `Unverified` and
`Skipped / notes`. Each result has one status (the Russian UI uses localized
labels for the non-OK statuses):

| Status | JSON value | Meaning and interpretation |
|---|---|---|
| `OK` | `ok` | The check passed (or an informational note was confirmed). |
| `WARN` | `warn` | Non-blocking warning or limitation; review it, but it does not fail the check. |
| `FAIL` | `fail` | Blocking problem; fix it before installing or repair the installed application; exit status is `1`. |
| `SKIP` | `skip` | The check was not run, for example the Qt probe when PySide6 is unavailable or systemd when it is unavailable. A skipped check is not proof of success. |
| `UNVERIFIED` | `unverified` | A required condition could not be confirmed, for example unknown x86-64 CPU flags. Review it manually; with no `FAIL` the exit status is still `0`, but the verdict says installation is not confirmed. |

At the end, the report prints a localized summary (passed, warnings, failed
checks, root causes, skipped, unverified), `Verdict:` and `Next:`. Related
failures from one cause are merged in the text report; for example, an
unusable selected Python interpreter can fail both Python and PySide6 checks
and is shown as one root cause with `Failed checks:` in `Details`, so the
`failed checks` count can exceed `root causes`. `Details:` carries the
technical error and `Recommendation:` suggests a safe next step. The verdict
priority is `FAIL` → `UNVERIFIED` → `WARN`+`SKIP` → `SKIP` → `WARN` → `OK`.

The exit status is `1` when at least one result has status `FAIL`, and `0`
otherwise, including reports whose only non-OK results are `WARN`, `SKIP` or
`UNVERIFIED`. Check the summary, verdict and JSON counts rather than relying
on the exit status alone. The same `exit_code` is written to JSON.

`--json` prints a stable, language-independent report for scripts, logs and
regression checks. It contains no localized prose; the output is identical
under English and Russian locales or configuration. The following is an
**abridged example**: `checks` shows only one of the many checks and omits the
rest; `counts` is illustrative rather than a complete report from this machine.

```json
{
  "ok": true,
  "exit_code": 0,
  "counts": {"ok": 12, "warn": 0, "fail": 0, "skip": 2, "unverified": 0},
  "checks": [
    {
      "id": "pyside6",
      "group": "pyside6",
      "severity": "required",
      "status": "ok",
      "message_key": "diag.pyside6.exact",
      "recommendation_key": null,
      "params": {"version": "6.12.1", "python": "/usr/bin/python3"},
      "data": {}
    }
  ]
}
```

`ok` is `true` when `exit_code` is `0` (no failed checks); it does not mean
that every check was run or verified—inspect `counts` and each status. `group`
identifies the area (`os`, `cpu`, `python`, `pyside6`, `qt`, `disk`,
`permissions`, `desktop`, `config`, `systemd`, `path`, and `install` in
`doctor`); `severity` is `required`, `warning` or `info`. Stable check IDs
include `os`, `cpu.x86_64_v2` (or `cpu.architecture`), `python.version`,
`python.sqlite3`, `python.ssl`, `python.zoneinfo`, `python.venv`, `pyside6`,
`pyside6.download` (only when a download is required), `qt`, `disk.*`,
`permissions.*`, `desktop`, `desktop.gsettings`,
`desktop.xfce`/`desktop.lxqt`, `desktop.resolution`, `config`, `systemd`,
`systemd.timer`, `path`, and `install`. `message_key` and
`recommendation_key` are localization keys; `params` and `data` are
structured values. For example:

```sh
./install.sh --check
./install.sh --check --json
./install.sh --check --json --python /usr/bin/python3
~/.local/bin/coinpaper-lite doctor
~/.local/bin/coinpaper-lite doctor --json
```

## Installation and update details

**Optional pre-install diagnostics before installation.** From the extracted
0.1.0 archive, before running the installer you can run:

```sh
./install.sh --check
```

This check is read-only and does not install files or change configuration,
units or wallpaper. Add `--json` for machine-readable output and
`--python PATH`, `--setup-venv` or `--venv-dir PATH` to inspect a planned
Python/virtualenv without creating it. The 0.1.0 archive includes this flag;
the earlier beta.2 archive does not. See
[Environment diagnostics](#environment-diagnostics) for statuses, exit codes
and JSON interpretation.

**Installation and update command:** extract the archive (the download links
above point to `coinpaper-lite-0.1.0.zip`) and run as your desktop user:

```sh
./install.sh
```

`install.sh` is the one-command installer. It uses the current Python without
a virtualenv only when that interpreter imports exactly PySide6 6.12.1;
otherwise it creates `$XDG_DATA_HOME/coinpaper-lite-venv` and installs
PySide6 6.12.1 and its dependencies there. `--python PATH` can select another
interpreter that already imports PySide6 (the installer warns if its version
differs from 6.12.1); `--setup-venv` and `--venv-dir PATH` request a virtualenv
explicitly. A complete managed virtualenv with PySide6 6.12.1 is reused
without downloading. It then copies the application to
`$XDG_DATA_HOME/coinpaper-lite` (default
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
`--python PATH`, `--force` and `--units-only`, plus removal options
`--uninstall`, `--keep-venv`, `--remove-venv` and `--purge`.
`--no-systemctl` is honored during installation and uninstall. `--check`
enables read-only diagnostics and `--json` is accepted only together with
`--check`. It writes `coinpaper-lite.service` and `coinpaper-lite.timer` to
`$XDG_CONFIG_HOME/systemd/user`.

`./install.sh` is recommended for normal updates as well as installation; it
preserves configuration, the saved wallpaper backup, quote cache and the
managed virtualenv.

**Installer and update summary:** installer and update messages are localized
in English/Russian using the configured language when valid, otherwise the
locale. The final summary reports installation type
(new or update with preserved configuration), application state and path,
configuration state and path, systemd units, desktop launcher, an optional
`PATH` hint, wallpaper and timer states, result, and copyable `Next`/`Then`
commands. Long paths are wrapped but shell-quoted, recommended commands are
not split across lines, and `--enable --no-systemctl` without `--apply`
recommends the manual apply command. If the first apply fails or times out,
the application stays installed, timer setup continues, the retry command is
printed and the exit status is nonzero. Passing `--no-systemctl` skips
systemctl calls during installation even when `--enable` is set. Passing
`--units-only` reports a possible partial unit update (for example service
written but timer failed) and recommends retrying with
`./install.sh --units-only`.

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
--interval 5`; after a manual CLI edit run `./install.sh --units-only` (or
`python3 install.py --units-only`) followed by `systemctl --user daemon-reload`
and `systemctl --user restart coinpaper-lite.timer` if the interval changed. To
update Lite, extract the new archive and run `./install.sh` again as your
desktop user.

## Automatic installation and risks

**Version note:** the localized installer/uninstaller messages, structured
errors, detailed uninstall summary, stricter wallpaper-backup validation and
the managed-virtualenv checks described below are included in 0.1.0; the
earlier beta.2 archive does not include them. See
[PRIVACY.md](PRIVACY.md) and [SECURITY.md](SECURITY.md) for data flows, local
storage, trust boundaries and limitations.

`./uninstall.sh` or `coinpaper-lite uninstall` handles an owned user timer
first: it is stopped and disabled through `systemctl --user`. If `systemctl` is
unavailable or the stop/disable command fails, uninstall aborts with a nonzero
status before restoring the wallpaper or removing owned unit files, the
application or the backup. Only an explicit `--no-systemctl` skips these
systemd calls and lets uninstall proceed without stopping the timer. If no
owned timer exists, the systemd stop step is skipped. After the timer step,
uninstall restores the wallpaper saved before the first apply, then removes
owned unit files, the application, link and desktop launcher. The
installer-managed virtualenv is kept by default: its path and disk usage are
printed. `--keep-venv` is accepted for compatibility and also preserves it.
`--purge` removes configuration, state and quote cache paths but does not
remove the virtualenv; it skips absent paths and symlinked paths (including
dangling links), and skips a directory containing an existing virtualenv path
recorded in metadata. The uninstaller prints the removed, restored and kept
paths in a localized uninstall summary, localizes `--purge` and `--remove-venv`
messages and refusal reasons, and keeps the confirmation default as `No`
(`[y/N]`). Errors from stopping the timer, taking the operation lock or
restoring the wallpaper are localized with cause, consequences, technical
details and a recommended action; corrupted wallpaper backups are reported
separately from desktop-environment failures, and restore failure does not
claim wallpaper settings were unchanged because an adapter may have partially
applied them. Only explicit `--remove-venv` removes the virtualenv:
before asking for confirmation it requires `managed_venv` to be strictly
boolean `true`, checks the managed marker (a regular file, not a symbolic
link), that the environment is not marked tainted or incomplete, an absolute
canonical path without symlink components, and that the path is not a home,
home ancestor or protected system directory; on any doubt it is kept with the
reason. After an affirmative answer it repeats the safety validation and
checks the previously loaded in-memory installation metadata (the application
directory has already been removed, so metadata is not re-read from disk):
`managed_venv` must still be strictly boolean `true`, the path must be
unchanged, and marker content/identity and directory identity must be
unchanged; if anything changed, the virtualenv is kept and the reason is
printed. Combining `--keep-venv` and `--remove-venv` is an error.

The scripts never call `sudo` and do not modify system packages, root files or
system units. They write only below the user's home/XDG directories, the user
systemd directory and the desktop's wallpaper settings. Installer/update
rollback and uninstall/restore errors are reported in localized
cause/consequences/details/recommended-action sections, including successful
versus incomplete rollback, every affected path, preserved backup or
previous-package paths and partial virtualenvs; a failed update keeps the
previous installation when rollback succeeds and reports the preserved path
when it cannot complete. If a virtualenv is
needed and `python3-venv` is missing, installation stops with the
`sudo apt install python3-venv` hint. Installation has two separate network
activities. First, `pip` downloads the pinned PySide6 6.12.1 distribution and
its dependencies only when a virtualenv must be populated (typically several
hundred MiB of disk space); with the default options no virtualenv is created
and no package download occurs when the current interpreter already has
exactly PySide6 6.12.1, and `--python PATH` also avoids the download when that
interpreter can import PySide6 (a warning is printed if its version differs).
Before creating a new virtualenv or starting pip, the installer checks the
interpreter that will run pip against the official PySide6 6.12.1 wheel
requirements. A confirmed mismatch stops with an English or Russian error
before any virtualenv directory, marker or pip command is created; uncertain
libc/platform/ABI information prints a warning and continues. Alternative pip
sources, including the target virtualenv's `pip.conf`, are respected without
printing URLs or secrets; an explicit official PyPI index URL does not suppress
the early refusal, and `PIP_CONFIG_FILE=/dev/null` disables file configuration.
Second, `./install.sh` automatically runs the first `apply` with quote
refresh, so it also sends the public HTTPS quote requests described below to
the exchanges; `python3 install.py` without `--apply` does not perform this
quote request (a package download may still occur if a virtualenv is needed).

Main risks and safeguards: the first apply changes the desktop wallpaper, but
the previous value is saved in `backup.json` and restored by `restore` or
uninstall; if restoring fails, uninstall stops and keeps the application and
backup. The installer refuses to overwrite an unrelated
`~/.local/bin/coinpaper-lite` unless `--force` is used, and removes the
virtualenv only when `--remove-venv` is confirmed and the post-confirmation
recheck passes. The timer runs as a
short user process every interval (about 0.2–1% of one core on average and
around 170–180 MiB peak RSS during a cycle, Aurora heavier; measured with the
earlier Core v0.1.3 bundle and not re-measured for Core v0.1.4–v0.1.6
(beta.3–0.1.0)); it does not stay resident between runs. One image is applied
to all monitors.

## Commands

| Command | Action |
|---|---|
| `init [--scene ... --width ...]` | Create or update the configuration. Without options an existing file is an error; `--force` resets unspecified options to defaults. |
| `apply [--offline] [--json]` | Refresh the quote, render one frame, save the backup on first use and set the wallpaper. |
| `render [--output FILE] [--offline]` | Render one PNG without touching the desktop. |
| `restore [--json]` | Restore the wallpaper saved before the first `apply` and remove the backup. |
| `status [--json]` | Show configuration, detected desktop, backup, last frame and cache files. |
| `stats [--json]` | Summarize cycle timings, CPU, peak RSS and estimated average CPU. |
| `units [--launcher PATH] [--json]` | Write the systemd user service and timer from the configuration. |
| `doctor [--json] [--python PATH \| --setup-venv \| --venv-dir PATH]` | Run read-only environment and installation diagnostics; see [Environment diagnostics](#environment-diagnostics). |
| `settings` | Open the PySide6 settings window; changes apply manually on save. |
| `uninstall [--keep-venv \| --remove-venv] [--purge] [--no-systemctl]` | Restore the wallpaper and remove the installed application; keep the virtualenv by default (`--remove-venv` asks for confirmation with default `No`, `--purge` does not remove the virtualenv). |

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
`$XDG_CACHE_HOME/coinpaper-lite`. By default, configuration, `current.png`,
statistics and quote caches remain after removing the application. `restore`,
and uninstall when a wallpaper backup exists, remove `backup.json` and
`last.json` after restoring the wallpaper; if restoring fails, the backup (and
the application during uninstall) is kept so the operation can be retried.
The `--purge` rules are described under Uninstall and restore.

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

**Version note:** the localized uninstall/restore output, path-bearing
summary, stricter backup validation, structured errors, post-confirmation
revalidation and strict marker checks described below are included in 0.1.0;
the earlier beta.2 archive does not include them.

```sh
~/.local/bin/coinpaper-lite restore
./uninstall.sh
```

`uninstall.sh`, `python3 install.py --uninstall` and
`~/.local/bin/coinpaper-lite uninstall` handle an owned timer first: it is
stopped and disabled through `systemctl --user`. If `systemctl --user` is
unavailable or stopping or disabling it fails, uninstall aborts with a nonzero
status before restoring the wallpaper and before removing owned unit files,
the application or the backup. Only an explicit `--no-systemctl` skips these
systemd calls and lets uninstall continue without stopping the timer. If no
owned timer exists, the systemd stop step is skipped. After the timer step,
the previous wallpaper is restored when a backup exists, then owned unit
files, the installed application and link are removed. The uninstall output
and final summary are localized and list the removed items,
the restored wallpaper backup path and the kept paths (application data,
configuration, state/measurements, cache, virtualenv and foreign paths where
applicable). The `restore` command is localized as well, keeps the backup when
restoration fails, and reports the path used. Lock-busy, timer-stop, refusal
and restore errors use localized cause, consequences, details and recommended
action sections (including preserved paths); a corrupted wallpaper backup is
reported separately from a desktop-environment error. GSettings and XFCE
validate the whole backup before writing any wallpaper value; malformed keys
are reported as a backup error rather than an unhandled exception, while
legacy XFCE backups with numeric string `style` values remain readable. If an
adapter fails part-way, the message does not claim wallpaper settings were
unchanged. The
installer-managed virtualenv is kept by default and its path and size are
reported; `--keep-venv` is accepted for compatibility. `--purge` also removes
the configuration, state and quote cache paths but never the virtualenv: it
skips absent paths and symbolic links (including dangling links), unlinks a
regular file, recursively removes a directory, and skips a directory if
installation metadata records an absolute virtualenv path that still exists
and equals or lies inside it. `--purge` and `--remove-venv` progress,
skip/refusal reasons and summaries are localized; the `--remove-venv` warning
keeps the default answer `No` (`[y/N]`). `--remove-venv` removes the virtualenv only
after `managed_venv` is strictly boolean `true`, the marker, path, protection
and taint checks have passed, and the user has confirmed the warning. After
confirmation it repeats those checks and
checks the previously loaded in-memory installation metadata (the application
directory has already been removed): `managed_venv` must still be strictly
boolean `true`, and the path, marker content/identity and directory identity
must be unchanged; if anything changed, the virtualenv is kept and the reason
is printed.
If `coinpaper-lite` is reported as `command not found`, the application is
usually installed but `~/.local/bin` is not in `PATH`: use
`~/.local/bin/coinpaper-lite uninstall` or `./uninstall.sh` from the extracted
archive. Configuration, cache and measurements stay in place unless `--purge`
is passed. If restoring fails, the application files and backup are kept so
recovery can be retried. `--no-systemctl` skips systemctl calls (see the timer
rule above), and `--keep-venv` keeps the virtualenv. Uninstall and restore
errors never recommend bypassing these protections or manually deleting
user data. `restore --json` keeps its machine-readable JSON output.

## Release and verification

This is the first stable release, Coinpaper Lite 0.1.0, with bundled Coinpaper
Core v0.1.6 (`155ed0278b6289bfc83183378c2a1c4f5e9f75db`). It carries forward
the beta.5 feature set without new behavior. The 0.1.0 candidate has been
verified in isolation: clean install, update from the published beta.5 archive
preserving settings, wallpaper backup, quote cache and managed virtualenv,
uninstall with exact wallpaper restore, and a static Landscape check with
Core 0.1.6. It also passed the final hardware check on Linux Mint XFCE X11
(`x86_64`, Python 3.14.4, one active monitor eDP-1 at 1920×1080) on
30 December 2026: 17 PASS, 0 FAIL, 0 SKIP in 35 seconds. The check installed
published beta.5, fetched live quotes and changed settings, updated to 0.1.0
with Core 0.1.6, preserved configuration, wallpaper backup, quote cache and
managed virtualenv, confirmed the timer as enabled and active before and after
the update, ran `doctor` in Russian and English with matching normalized JSON,
passed `apply --offline`, `status` and `--units-only`, uninstalled while
declining virtualenv removal, stopped the timer and restored the original XFCE
wallpaper properties byte-for-byte. Actual periodic timer firing was not tested
in this run. The check ran on candidate `f349d9d`; the final 0.1.0 archive
differs from the checked archive only in documentation. No live 0.1.0 checks
were performed on MATE, Cinnamon, GNOME or LXQt; historical results below
remain scoped to earlier versions. Beta.5 and beta.4 were verified in isolation
only. Beta.3 was checked on Linux Mint with one active monitor. See
[Limits and testing](#limits-and-testing) for the results and the scope of the
desktop checks.

## Limits and testing

The 0.1.0 candidate was verified in isolation, including a clean install, an
update from the published beta.5 archive preserving settings, wallpaper backup,
quote cache and managed virtualenv, uninstall with exact wallpaper restore, and
a static Landscape render check with bundled Core 0.1.6. It also passed the
final live hardware check on 30 December 2026 in Linux Mint XFCE X11:
`x86_64`, Python 3.14.4, one active monitor eDP-1 at 1920×1080, 17 PASS,
0 FAIL, 0 SKIP in 35 seconds. The check installed published beta.5, fetched
live quotes and changed settings, updated to 0.1.0 with Core 0.1.6, preserved
configuration, wallpaper backup, quote cache and managed virtualenv, confirmed
the timer as enabled and active before and after the update, checked `doctor`
in Russian and English with matching normalized JSON, passed `apply --offline`,
`status` and `--units-only`, uninstalled while declining virtualenv removal,
stopped the timer and restored the original XFCE wallpaper properties
byte-for-byte. Actual periodic timer firing was not tested in this run. The
check ran on candidate `f349d9d`; the final 0.1.0 archive differs from the
checked archive only in documentation. Only Linux Mint XFCE X11 has a completed
0.1.0 live check: MATE, Cinnamon, GNOME and LXQt results below are historical
and apply only to the earlier versions listed. Beta.5 and beta.4 were verified
in isolation only. The beta.3 candidate was tested on Linux Mint with one
active monitor; the final beta.3 ZIP differs from the hardware-tested candidate
only in the English and Russian README and CHANGELOG files. Historical short
checks did not cover sleep, reboot, scaling or multiple monitors. Exact desktop
package versions were not recorded in the historical logs.

| Environment | Lite versions verified live | Verified live scenarios | Remaining limits and status |
|---|---|---|---|
| Linux Mint, XFCE, X11, x86_64, Python 3.14.4 | 0.1.0 | Final hardware check on 30 December 2026, one active monitor eDP-1 1920×1080: installed published beta.5, fetched live quotes and changed settings; updated to 0.1.0 with Core 0.1.6; preserved config, wallpaper backup, quote cache and managed venv; timer enabled/active before and after update; `doctor` EN/RU with normalized JSON match; `apply --offline`, `status`, `--units-only`; uninstall declined venv removal; timer stopped and exact original XFCE properties restored (byte-for-byte). 17 PASS, 0 FAIL, 0 SKIP in 35 s. | Actual periodic timer firing was not tested in this run. The check ran on candidate `f349d9d`; the final 0.1.0 archive differs only in documentation. No live 0.1.0 checks were performed on other desktops. |
| Linux Mint 27 (Adrien), XFCE, X11, 1920×1080 | alpha.7, alpha.10, alpha.11, alpha.12, beta.3 | alpha.7: installation, timer, `image-style` creation and restore. alpha.10: two active monitors from installation, sleep and reboot. alpha.11: eDP-1 with HDMI-3 hotplug and return, settings window, XRandR transform scaling, sleep and reboot (48 PASS, 1 accepted exception for a pre-existing `current.png` path on another property). alpha.12: short check of update alpha.11 → alpha.12, all scenes, timer, uninstall and restore (35 PASS). beta.3: fresh install with managed virtualenv, timer, diagnostics EN/RU, offline refresh, unit regeneration and uninstall; original wallpaper return visually confirmed. | Historical results for earlier versions only, not a 0.1.0 check on this environment. Exact Xfce package version was not recorded. The beta.3 automated A6 stopped on a test-kit timer defect (fixed in L3.3) before comparing XFCE properties and retained files; the 0.1.0 hardware check above used the corrected kit and closed that gap. Debian 13 Xfce 4.20.1 is unsupported on CPUs without x86-64-v2. |
| Linux Mint MATE, X11, 1920×1080 | alpha.7, alpha.12, beta.2 → beta.3 | alpha.12: fresh install with managed virtualenv and PySide6 6.12.1, saved `picture-filename` backup, all five scenes with live Coinbase, timer cycle, uninstall preserving virtualenv/configuration/measurements, wallpaper restore (27 PASS); user confirmed exchange label above the bottom panel. beta.3: update from beta.2 — all 15 checks passed with L3.3; settings, backup and managed virtualenv preserved; diagnostics and offline refresh passed; uninstall with `--purge` restored the exact GSettings value and kept the virtualenv. | Historical results for earlier versions only; no live 0.1.0 check. Exact Mint and MATE package versions were not recorded. One monitor and managed virtualenv only; settings window, scaling, sleep, reboot, multi-monitor and manual checklist were not covered. |
| Linux Mint 22.3 (Zena), Cinnamon, X11, 1920×1080 | alpha.2, alpha.4, alpha.5 → alpha.6 | Fresh install with managed virtualenv and PySide6 6.12.1, live Coinbase cycles and timer, update preserving configuration/backup/virtualenv, settings window opened from the menu (alpha.4/alpha.5), uninstall and wallpaper restore; alpha.5→alpha.6 — 39 PASS. | Historical results for earlier versions only; no live 0.1.0 check. Exact Cinnamon package version was not recorded. No live check after alpha.6; scaling, sleep, reboot and second monitor were not tested. |
| Ubuntu 26.10 (Stonking Stingray), GNOME, Wayland, 3072×1728 | alpha.5 → alpha.6 | Install with an existing virtualenv, update preserving configuration/backup/virtualenv, live Coinbase timer cycle, uninstall and system wallpaper restore; 43 PASS. | Historical results for earlier versions only; no live 0.1.0 check. Exact GNOME Shell version was not recorded. No live check after alpha.6; scaling, sleep, reboot and second monitor were not tested. |
| Ubuntu 26.04.1 LTS / Lubuntu (Resolute Raccoon), LXQt, X11, 1920×1080 | alpha.9 | QEMU/KVM: install, live Coinbase timer, wallpaper restore (37 PASS). Physical laptop: install with managed virtualenv, live timer, visible label above the panel, uninstall and system wallpaper restore (38 PASS). | Historical results for earlier versions only; no live 0.1.0 check. Exact LXQt package version was not recorded. No live check after alpha.9; scaling, sleep, reboot and second monitor were not tested. |

- Only one frame is rendered per cycle. Idle CPU and RAM are zero between
  runs; each timer run starts a short Python and Qt process.
- A failed quote refresh keeps the last valid frame workflow and marks it
  stale after 15 minutes. A failed render keeps the previous wallpaper file.
- The application was measured on the development laptop with cached synthetic
  quotes in fresh processes using the earlier Core v0.1.3 bundle; these figures
  have not been re-measured for Core v0.1.4–v0.1.6 (beta.3–0.1.0). A 1280×720
  Landscape
  cycle averaged 0.99 s wall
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
  and the settings/apply path. Beta.3 added isolated coverage for the
  read-only `--check`/`doctor` diagnostics and language-independent JSON,
  English/Russian CLI help and reports, installer/update summaries and
  structured rollback diagnostics, and localized uninstall/restore behavior
  including backup validation and `--remove-venv` refusals; Core delivery
  checks cover Core v0.1.6. Beta.4 added isolated install, update from the
  published beta.3 archive preserving settings, wallpaper backup and quote
  cache, and uninstall checks. Beta.5 added the static Landscape render check.
  The 0.1.0 candidate adds isolated install, update from the published beta.5
  archive preserving settings, wallpaper backup, quote cache and managed
  virtualenv, and uninstall checks, and completed the final Linux Mint XFCE X11
  hardware check on 30 December 2026 (17 PASS, 0 FAIL, 0 SKIP, 35 s; actual
  periodic timer firing not tested). The final 0.1.0 archive differs from the
  hardware-tested candidate only in documentation. Beta.1 was tested in isolation.
  Beta.2 was also installed on MATE as the starting point for the beta.3
  update. The earlier multi-monitor, sleep and reboot checks were performed on
  XFCE.
- Quote requests are public HTTPS `GET` requests with an empty body to
  Coinbase, Kraken or Bitstamp. Coinbase receives the selected symbol
  (`BTC`, `ETH` or `SOL`), granularity in seconds and Unix `start`/`end`
  bounds; Kraken receives the pair (`XBTUSD`/`ETHUSD`/`SOLUSD`) and candle
  interval in minutes; Bitstamp receives the pair
  (`btcusd`/`ethusd`/`solusd`), step in seconds and candle count. All requests
  include the static `User-Agent: Coinpaper-Core/0.1.6` header and normal
  HTTP/TLS metadata such as the source IP address and standard protocol
  headers. No API keys, cookies, account names, device identifiers, city
  names, coordinates, configuration files or usage statistics are sent; city
  lookup is local. `urlopen` uses the system trust store and honors the usual
  proxy environment variables when set.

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
for the preserved alpha.12 archives and are not rebuilt for beta.1, beta.2,
beta.3, beta.4, beta.5 or 0.1.0.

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
