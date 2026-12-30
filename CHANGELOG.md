# Coinpaper Lite 0.1.0 — changes since 0.1.0-beta.5

## Release

- First stable Coinpaper Lite 0.1.0 release.
- Application version raised to 0.1.0.
- No new features are added in this release. The bundled Coinpaper Core remains
  v0.1.6 (`155ed0278b6289bfc83183378c2a1c4f5e9f75db`) with the unchanged
  27-file manifest, shader binaries, public interfaces and
  `User-Agent: Coinpaper-Core/0.1.6`.

## Documentation and verification

- README.md and README.ru.md document the stable 0.1.0 archive, the beta.5
  archive boundary, the honest compatibility matrix by desktop and the
  remaining verification limits.
- RELEASE_NOTES.md/RELEASE_NOTES.ru.md, PRIVACY.md/PRIVACY.ru.md and
  SECURITY.md/SECURITY.ru.md are updated for Lite 0.1.0 and Core v0.1.6.
  SECURITY documents the enabled GitHub Private Vulnerability Reporting
  channel; no response-time commitment or support SLA is stated.
- Updated the installed-version test expectation to 0.1.0 while preserving
  historical beta.2 fixtures.
- The 0.1.0 candidate passed the full isolated test suite and isolated checks
  of clean install, update from the published beta.5 archive preserving
  settings, wallpaper backup, quote cache and managed virtualenv, and
  uninstall with exact wallpaper restore. The static Landscape check with
  bundled Core 0.1.6 was repeated for the stable candidate.
- The final Linux Mint XFCE X11 hardware check was completed on candidate
  `f349d9d` on 30 December 2026: 17 PASS, 0 FAIL, 0 SKIP in 35 seconds
  (`x86_64`, Python 3.14.4, one active monitor eDP-1 1920×1080). It installed
  published beta.5, fetched live quotes and changed settings, updated to 0.1.0
  with Core 0.1.6, preserved configuration, wallpaper backup, quote cache and
  managed virtualenv, confirmed timer enabled/active before and after update,
  checked `doctor` EN/RU with matching normalized JSON, passed `apply
  --offline`, `status`, `--units-only`, uninstalled while declining virtualenv
  removal, stopped the timer and restored original XFCE properties
  byte-for-byte. Actual periodic timer firing was not tested. The hardware
  check kit remains internal and outside the archive and public history; the
  final 0.1.0 archive differs from the checked candidate only in documentation.
  No live 0.1.0 checks were performed on other desktops; earlier desktop
  results remain historical and scoped to their listed versions.

# Coinpaper Lite 0.1.0-beta.5 — changes since 0.1.0-beta.4

## Release

- Fifth public beta release of Coinpaper Lite.
- Application version raised to 0.1.0-beta.5.
- No new Lite features are added in this release.

## Core

- Bundled Coinpaper Core updated to stable v0.1.6
  (`155ed0278b6289bfc83183378c2a1c4f5e9f75db`); the exact revision is recorded
  in `core.lock` and `coinpaper_lite/core/origin.json`. The 27-file core
  manifest is unchanged.
- Core 0.1.6 improves night scenes in Landscape: moonlit rock faces stand out
  against distant slopes and mist, twilight contrast follows the balance of
  sunlight and moonlight, and clouds gently dim the covered part of the Moon.
  Only `Landscape.js`, `Sky.js` and the HTTP client version in
  `scripts/quotes.py` change in the runtime; shader binaries and public
  interfaces are unchanged from Core 0.1.5.
- Core quote requests use `User-Agent: Coinpaper-Core/0.1.6`; Lite needs no
  adapter or API changes for the update.

## Documentation and tests

- README.md and README.ru.md document Core v0.1.6, the beta.4 archive boundary,
  the static Landscape render check and the revised verification history.
- Updated the installed-version test assertion to 0.1.0-beta.5 while preserving
  the historical beta.2 fixtures.
- The beta.5 candidate passed the full isolated test suite, isolated checks of
  clean install, update from the published beta.4 archive preserving settings,
  wallpaper backup and quote cache, and uninstall with exact wallpaper restore,
  plus a static Landscape render check with bundled Core 0.1.6. Live desktop
  checks for beta.5 have not been performed yet.

# Coinpaper Lite 0.1.0-beta.4 — changes since 0.1.0-beta.3

## Release

- Fourth public beta release of Coinpaper Lite.
- Application version raised to 0.1.0-beta.4.
- No new Lite features are added in this release.

## Core

- Bundled Coinpaper Core updated to stable v0.1.5
  (`b0f9228a10c15879c3fe5f92e7ddf21a30913277`); the exact revision is recorded
  in `core.lock` and `coinpaper_lite/core/origin.json`. The 27-file core
  manifest is unchanged.
- Core 0.1.5 restores crisp edges on both sides of the Aurora chart fill with a
  single shape, removing the vertical seam observed at 175% scaling while
  keeping the latest-price halo. The other four scenes, shader binaries and
  public interfaces are unchanged from Core 0.1.4.
- Core quote requests use `User-Agent: Coinpaper-Core/0.1.5`; Lite needs no
  adapter or API changes for the update.

## Documentation and tests

- README.md and README.ru.md document Core v0.1.5, the beta.3 archive boundary
  and the revised verification history.
- Updated the installed-version test assertion to 0.1.0-beta.4 while preserving
  the historical beta.2 fixtures; stabilized CLI locale comparisons by fixing
  reported disk-space values.
- The beta.4 candidate passed the full isolated test suite and isolated checks
  of clean install, update from beta.3 preserving settings, wallpaper backup
  and quote cache, and uninstall with wallpaper restore. Live desktop checks
  for beta.4 have not been performed yet.

# Coinpaper Lite 0.1.0-beta.3 — changes since 0.1.0-beta.2

## Release

- Third public beta release of Coinpaper Lite.
- Application version raised to 0.1.0-beta.3.

## Core

- Bundled Coinpaper Core updated to stable v0.1.4
  (`7f70f7ca2f2eff127184b3fa1e3044efad4b2bd8`); the exact revision is recorded
  in `core.lock` and `coinpaper_lite/core/origin.json`. The 27-file core
  manifest is unchanged.
- Core 0.1.4 updates the rendered scenes: Aurora edge fade and latest-price
  halo, Blueprint high/low label spacing, Terminal price scale and
  current-price highlight, Landscape Sun/Moon lighting with varied stars,
  earthshine and a time-of-day beacon, and immediate target-color snap when a
  chart is paused.
- Core quote requests use `User-Agent: Coinpaper-Core/0.1.4`; Lite needs no
  adapter or API changes for the update.

## Diagnostics

- Added read-only pre-install `./install.sh --check` and installed-copy
  `coinpaper-lite doctor` diagnostics, with human-readable EN/RU reports and a
  stable language-independent `--json` report.
- Checks cover OS, x86-64-v2 CPU features, Python and standard-library modules,
  PySide6 and offscreen Qt/OpenGL, disk space and permissions, desktop
  tools/schema and resolution, configuration, user systemd/timer and PATH;
  `doctor` also checks the installed package, metadata, interpreter and
  managed virtualenv.
- Statuses, exit code (1 only when a required check fails), verdict priority,
  root-cause grouping and localization rules are described in README.

## Localization and installer/update

- Added English/Russian localization for CLI help and argument errors,
  diagnostics, installer/update summaries and progress, first apply and timer
  handling, `--units-only`, structured install/rollback errors and
  uninstall/restore messages; a valid configured `language` wins over locale.
  Routine success output of `init`, `apply`, `render`, `status` and `stats`
  remains English.
- Added a unified installation/update summary with installation type,
  application and configuration paths, systemd units, desktop launcher, PATH
  hint, wallpaper/timer states, result and copyable shell-quoted commands.
- First-apply `subprocess.TimeoutExpired`/`OSError` keeps the application
  installed, continues timer setup, prints a retry command and returns a
  nonzero status; `--no-systemctl` takes priority over `--enable`; manual-apply
  guidance is shown for `--enable --no-systemctl` without `--apply`;
  `--units-only` reports possible partial unit updates and the retry command.
- Structured installation/update/rollback errors report cause, consequences,
  technical details and recommended action; successful and incomplete rollback
  are distinguished, with affected paths, preserved backup/previous-package
  paths and partial virtualenvs; recommendations do not bypass protections or
  advise deleting user files.

## Uninstall and restore

- Localized uninstall/restore output and final summary report removed,
  restored and kept paths, including localized `--purge` and `--remove-venv`
  messages and refusal reasons; the `--remove-venv` confirmation defaults to
  `No`.
- GSettings validates the whole backup before writing any value, malformed
  backup `keys` raise `BackupError` instead of `ValueError`, and XFCE keeps
  compatibility with legacy numeric-string `style` values while rejecting
  invalid values.
- Corrupted wallpaper backups are distinguished from desktop-environment
  errors, and partial adapter failures do not claim wallpaper settings were
  unchanged. Existing ownership, symlink, lock and managed-virtualenv
  protections remain in place.

## Documentation and tests

- Added bilingual `PRIVACY.md`/`PRIVACY.ru.md` and
  `SECURITY.md`/`SECURITY.ru.md`; both are included in the release archive
  together with the READMEs, CHANGELOGs, installer and bundled Core.
- README.md and README.ru.md document Core v0.1.4, the diagnostics,
  localization, installer/update and uninstall/restore behavior, and the
  beta.2 archive boundary.
- Added isolated regression tests for diagnostics, localization, installer and
  update summaries, structured errors and rollback, uninstall/restore, backup
  validation and archive packaging.
- The beta.3 candidate passed 356 isolated tests and all 15 checks for
  the update from beta.2 on Linux Mint MATE. On XFCE, the tester confirmed
  wallpaper restoration after uninstall. The automated check stopped at
  the removed timer unit before verifying the restored settings and retained
  files.

# Coinpaper Lite 0.1.0-beta.2 — changes since 0.1.0-beta.1

## Release

- Second public beta release of Coinpaper Lite.
- Application version raised to 0.1.0-beta.2.

## Core

- Bundled Coinpaper Core updated to stable v0.1.3
  (`342db601c44a591bc9317e9e8f745d26db7d3727`); the exact revision is recorded
  in `core.lock` and `coinpaper_lite/core/origin.json`.
- Landscape faces north for cities south of the equator in the bundled Core;
  no Lite scene or QML adapter changes are needed.
- Quote refresh failures caused by exchange clock evidence raise
  `ClockSkewError` in the bundled Core.

## Quotes and clock hint

- Lite catches `ClockSkewError` and, when no usable cache exists, reports a
  localized English or Russian hint to check the computer date and time.
- Existing cache snapshots remain usable when the refresh fails with clock
  skew; offline mode and automatic recovery after the clock is corrected are
  unchanged.
- `apply --json` and the settings window report domain errors without an
  internal exception prefix, and the GUI translates the clock hint when the
  interface language changes.

## Tests and documentation

- Added regression tests for localized clock hints, cache/offline fallback,
  automatic recovery and the southern-hemisphere Landscape clock projection.
- README.md and README.ru.md document Core v0.1.3, the clock hint and the
  southern-hemisphere view.

# Coinpaper Lite 0.1.0-beta.1 — changes since 0.1.0-alpha.12

## Release

- First public beta release of Coinpaper Lite.
- Application version raised to 0.1.0-beta.1.
- Bundled Coinpaper Core remains v0.1.1
  (`ae8b8e7effbec711a03c431a464a0f8deeaec0cd`); its 27 files, `core.lock` and
  license materials are unchanged.
- Installation, update, uninstall, settings, rendering and desktop adapter code
  is unchanged from 0.1.0-alpha.12.

## Documentation and checks

- README.md and README.ru.md updated for beta.1 with verified XFCE and MATE
  alpha.12 results, the live-verification table and remaining limitations.
- Added the automated Linux Mint MATE alpha.12 short-check kit and hardened the
  alpha.12 XFCE and MATE check scripts: symlink-safe log and configuration
  handling, propagated `systemctl stop` errors, and no configuration restore
  before installation starts.
- Added bilingual release notes for the first public beta release.

# Coinpaper Lite 0.1.0-alpha.12 — changes since 0.1.0-alpha.11

## Core

- Bundled Coinpaper Core updated to stable v0.1.1; the exact revision is
  recorded in `coinpaper_lite/core/origin.json` and `core.lock`.

## Installation, update and removal

- Application updates replace the installed package atomically, use unique
  staging directories and roll back on failure without deleting unrelated files.
- App, user unit and virtualenv ownership is verified before removal; foreign
  units are not disabled and uninstall aborts if the timer cannot be stopped.
- The installer-managed virtualenv is kept on uninstall by default and its path
  and size are printed. `--purge` does not remove it. Only `--remove-venv`
  removes it, after a warning, explicit confirmation and checks of the marker,
  canonical absolute path, symlinks and protected home/system directories.
  `--keep-venv` remains compatible; combining it with `--remove-venv` is an
  error.
- Partial and tainted virtualenvs are preserved and reused on retry; virtualenv
  scripts use the final absolute path; relative `--python` and `--venv-dir`
  arguments are made absolute.
- `desktop=auto` no longer freezes the detected desktop in generated units;
  `units` uses the installed launcher; a skipped first `--apply` is reported as
  a failure.

## Files, symlinks and rollback

- Atomic writes replace a final symlink instead of following it, so foreign
  target files and their permissions stay untouched; symlinked config, state and
  cache directories are rejected; settings rollback restores symlink paths.
- LXQt restore preserves the user configuration and `settings.conf` symlink
  semantics and refuses unsafe symlink changes; backups from another desktop
  are rejected.
- Wallpaper restore, systemd rollback and unknown service states are handled
  more safely; partial failures keep the backup and report rollback errors.

## Reliability and limits

- A corrupt `last.json` is ignored during apply and reported as `last_error` in
  `status`; an invalid `backup.json` is reported with its path and kept for
  safety.
- `stats.jsonl` rotates to `stats.jsonl.1` at 1 MiB; stats write failures do not
  break apply/restore; `stats summary` reads both files.
- Frame area is limited to `7680×4320` pixels.
- SQLite errors in the offline city index are reported as user-facing
  configuration errors.

## Live checks and tests

- Added a short Linux Mint XFCE check script and kit builder for alpha.12:
  update from alpha.11, settings preservation, scene/asset/period changes,
  timer, uninstall, default virtualenv preservation and wallpaper restore.
- Added a separate Linux Mint MATE live-check checklist.
- Extended XFCE script: missing/unlisted SHA256SUMS is an error, pre-existing
  `current.png` in the backup no longer causes a false failure, and uninstall
  expectations follow the new default virtualenv behavior.
- Added regression tests for symlink safety, damaged state, stats rotation and
  nonfatal writing, frame area, city-index errors, installer ownership and
  partial virtualenv recovery.
