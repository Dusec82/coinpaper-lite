# Coinpaper Lite — Security

This document describes the security properties and limitations of Coinpaper
Lite `0.1.0-beta.4` and its bundled Coinpaper Core v0.1.5. It covers the
installed application and its installer, updater and uninstaller. The
development scripts and GitHub Actions workflows in the source repository are
outside this scope. See [PRIVACY.md](PRIVACY.md) for the data flow and local
storage inventory.

## Trust model and privileges

Coinpaper Lite is a per-user desktop application. It is intended to run under
the user's own desktop account and does not require root access:

- installation, update, normal operation and uninstall never call `sudo` or
  modify system packages, system-wide units or root-owned files;
- the only privileged resources it changes are the current user's files below
  `$HOME` / XDG directories, the user's `systemd --user` units, and the
  desktop's wallpaper settings through the desktop's normal tools
  (`gsettings`, `xfconf-query` or `pcmanfm-qt`);
- it requests outbound HTTPS connections for exchange quotes and, only when a
  virtualenv must be populated, for `pip` package downloads; it opens no
  listening sockets or servers;
- it relies on the user's `PATH` and locally installed `systemctl`, `xrandr`,
  `gsettings`, `xfconf-query`, `pcmanfm-qt`, Python and systemd tools.

The application runs with the full privileges of the invoking user. It has no
separate privilege-dropping sandbox, AppArmor/SELinux profile or seccomp
filter; the same is true of the user systemd service it installs.

## User systemd units

When enabled, the installer writes two files under
`$XDG_CONFIG_HOME/systemd/user` (normally `~/.config/systemd/user`):

- `coinpaper-lite.service`:
  - `Type=oneshot`, `After=graphical-session.target`;
  - `ExecStart=<installed-launcher> apply`;
  - it does not freeze `XDG_CURRENT_DESKTOP`; with `desktop=auto` the desktop
    is resolved from the session environment at each run.
- `coinpaper-lite.timer`:
  - `OnActiveSec=15s`, `OnUnitActiveSec=<interval_minutes>min`,
    `AccuracySec=30s`, `Unit=coinpaper-lite.service`;
  - `WantedBy=timers.target`.

The installer runs `systemctl --user daemon-reload` and enables/starts the
timer (`enable --now coinpaper-lite.timer`). No system-wide unit is installed.
If `systemctl --user` is unavailable, installation warns and returns a nonzero
status while leaving the installed files in place.

Before overwriting units, the installer checks that any existing
`coinpaper-lite.service`/`.timer` belong to Coinpaper Lite; foreign units cause
installation to stop. On uninstall, the owned timer is stopped and disabled
first; if that fails, uninstall aborts and keeps the application, units and
wallpaper backup. Only after that the wallpaper is restored if a backup
exists; if restore fails, uninstall aborts before removing units, application
or backup. After a successful restore, owned unit files are removed (foreign
units are kept). `--no-systemctl` explicitly skips systemd calls.

The unit files are ordinary user-writable files (`0644`) in the user's
configuration directory. They do not use hardening directives such as
`NoNewPrivileges`, `ProtectSystem`, `ProtectHome`, `PrivateTmp` or resource
limits.

## Python virtualenv and dependencies

When the installer needs a virtualenv, it creates a user-owned environment at
`$XDG_DATA_HOME/coinpaper-lite-venv` by default (or at the path given to
`--venv-dir`), owned by the invoking user. A marker file
`.coinpaper-lite-venv` records the managed-by value, pinned PySide6 version,
state and tainted flag. The pinned dependency is PySide6 6.12.1.

- The installer never uses `sudo` or modifies system Python packages. It uses
  `python -m venv`, and runs `python -m pip install --disable-pip-version-check
  PySide6==6.12.1` only when the required PySide6 version is absent or
  incomplete in the target environment.
- The default path uses the interpreter running `install.py` without a
  virtualenv only when that interpreter can import exactly PySide6 6.12.1.
  `--python PATH` can select another interpreter with PySide6 (a warning is
  printed if its version differs from 6.12.1). `--setup-venv` and `--venv-dir`
  request a virtualenv explicitly.
- A complete managed virtualenv is reused across updates. Partial, failed or
  `tainted` environments are preserved and reported rather than deleted, so a
  failed setup does not remove unrelated files. Relative interpreter and
  virtualenv paths are converted to absolute paths, and generated virtualenv
  scripts use the final absolute path.
- On uninstall, the managed virtualenv is kept by default. `--remove-venv`
  first requires `managed_venv` to be strictly boolean `true` and checks that
  the environment has a valid managed marker (a regular file, not a symbolic
  link) that is not marked tainted or incomplete, a canonical absolute path
  without symlink components, and is not a home, ancestor-of-home or listed
  system directory; it then shows a warning and asks for an affirmative
  interactive answer. After confirmation it repeats the safety validation and
  checks the previously loaded in-memory installation metadata (the
  application directory has already been removed, so metadata is not re-read
  from disk): `managed_venv` must still be strictly boolean `true`, the path
  must be unchanged, and marker content/identity and directory identity must
  be unchanged; if any check fails, the virtualenv is preserved and the reason
  is printed. `--keep-venv` preserves it for compatibility and cannot be
  combined with `--remove-venv`. `--purge` never removes the virtualenv itself;
  during purge, a configuration, state or cache directory is skipped if
  installation metadata records an absolute virtualenv path that still exists
  and equals or lies inside that directory (see Removal below).

The pip invocation trusts the configured package index, proxy and certificate
store for the dependencies it downloads. Coinpaper Lite pins the PySide6
version but does not pin wheel hashes or bundle wheels. The virtualenv
directory is created with mode `0755`; effective access depends on the home
and XDG parent directory permissions and the process umask.

## User files, wallpaper backup and symlink handling

The application separates its data into user files:

- configuration `~/.config/coinpaper-lite/config.json` (written atomically,
  mode `0644`);
- state directory `~/.local/state/coinpaper-lite/` (created with mode `0700`
  when absent): `current.png`, `last.json`, `backup.json` (mode `0600`),
  `stats.jsonl`/`stats.jsonl.1`, `apply.lock` and temporary render files;
- quote cache `~/.cache/coinpaper-lite/` (created with mode `0700` when
  absent): public quote snapshots and lock files;
- optional installed app directory, launcher symlink, desktop entry and
  systemd user units described in [PRIVACY.md](PRIVACY.md).

Wallpaper backup behavior:

- Before the first wallpaper change, the adapter captures the desktop-specific
  previous wallpaper values into `backup.json` with mode `0600`. The backup
  records the desktop name and may contain the previous image paths,
  `image-style` values, and for XFCE/LXQt other wallpaper-related property or
  settings values. It is local and unencrypted.
- Later cycles keep the existing backup; XFCE may append monitor entries that
  appear later without overwriting existing entries.
- A backup belongs to one desktop. Applying it when the active adapter differs
  from the backup's desktop is refused before rendering and leaves the backup
  untouched, preventing a backup from one desktop from corrupting another
  desktop's settings. `restore` and uninstall use the desktop recorded in
  `backup.json`; run them in the original desktop session so that adapter can
  access that desktop's settings.
- `restore` and uninstall restore the wallpaper before removing the backup.
  If restore fails, the operation stops and the backup (and, for uninstall,
  the application) is kept so recovery can be retried.
- Atomic file writes create a temporary file in the target directory and
  replace the destination with `os.replace`; a final symlink is replaced
  rather than followed, protecting the symlink target from modification.
  Symlinked configuration, state and cache directories are rejected, stats
  writing refuses a symlinked `stats.jsonl`, and installer rollback restores
  directory-entry types including symlinks.
- The installer checks ownership/markers before replacing or removing the
  application directory, launcher link, desktop entry and units. Foreign
  files, symlinked directories, foreign units and unrelated desktop entries
  are preserved. `--force` allows replacing a conflicting launcher or desktop
  entry only; it does not bypass unit ownership checks.

Local permissions are not a confidentiality boundary against another process
running as the same user. Configuration, rendered images, statistics, quote
caches and the wallpaper backup are stored unencrypted; protect the account
with normal OS login/disk-encryption controls. The systemd user journal may
also contain service stdout/stderr messages under the journal's own retention
policy.

## Behavior when data is damaged

- Invalid or unreadable `config.json` (bad JSON, unknown fields, invalid
  values) produces a configuration error; the application does not silently
  replace it. Writes use atomic replacement and settings rollbacks restore
  prior bytes and permissions where possible.
- A corrupt or schema-invalid `backup.json` is treated as an error. The
  application refuses to overwrite or delete it, keeps the previous wallpaper
  backup for manual inspection, and stops the apply/restore/uninstall
  operation instead of guessing what to restore. `status` reports
  `backup_error`.
- A corrupt `last.json` is ignored during the next successful apply and
  reported as `last_error` by `status`; it does not prevent a new cycle.
- Invalid, misfiled or future quote cache snapshots are ignored by
  `read_cache` rather than pinned; the normal exchange refresh is attempted,
  and without a usable snapshot the previous wallpaper is left unchanged.
- Malformed lines in `stats.jsonl` are skipped by the statistics summary.
  Statistics write errors are non-fatal to the wallpaper cycle and are
  reported in the apply record. The file is rotated at 1 MiB keeping one
  previous file.
- Rendering uses a unique temporary directory/frame in the state directory.
  A failed render removes its temporary files and does not replace the
  previous `current.png`/wallpaper. A failed desktop adapter operation keeps
  the wallpaper backup for retry.
- Invalid LXQt settings, unsafe symlink changes or unreadable desktop tool
  output raise adapter errors; restore refuses unsafe changes and keeps the
  backup. Systemd stop/restart errors are checked rather than silently
  ignored.
- Quote refresh failures fall back to a valid local cache when available. A
  clock-skew failure from the bundled core is reported as a local hint only
  when no usable cache exists; a cached quote remains preferred, and offline
  mode makes no network requests.

## Secure installation, update and removal

1. **Distribution integrity.** Obtain `coinpaper-lite-0.1.0-beta.4.zip` and
   `SHA256SUMS` from the trusted release source and verify the archive
   (`sha256sum -c SHA256SUMS`) before extracting and running `./install.sh`.
   The installer itself does not verify an archive signature or checksum, and
   no code-signing key is embedded in the application. Reproducible builds
   are a release-verification aid, not proof of publisher identity.
2. **Installation.** The installer runs as the desktop user without `sudo`.
   It refuses to overwrite an unrelated application directory, launcher,
   desktop entry or foreign systemd unit unless the documented `--force`
   exception applies to the launcher/desktop entry. It copies the application
   into a unique staging directory and then replaces the installed package by
   sequential renames: an existing package is moved to a temporary backup
   path, and the staged directory is renamed into the target path. On failure
   of the staged copy or swap, the installer attempts to restore the previous
   package and snapshots of touched configuration/unit/desktop/link entries;
   rollback is best-effort, and if a rename or rollback fails the error reports
   the failure and any path where the previous package was kept. The whole install/update
   operation is not one atomic transaction: if the package swap succeeds but
   a later step (for example the first apply or timer enable) fails, the new
   package remains installed and the command returns a nonzero status. It may
   also leave a partial virtualenv on failure with its path reported.
3. **Updates.** Updating is performed by extracting the new archive and
   running `./install.sh` (or `install.py` with the desired flags). The package
   is replaced with the same staged sequential-rename procedure and
   best-effort rollback of the previous package and snapshotted
   configuration/unit/desktop/link entries. It is not an atomic transaction
   across all steps, and a failed update can leave partial changes or a
   preserved previous-package path reported in the error. On success
   configuration, wallpaper backup, quote cache and the managed virtualenv are
   preserved. There is no server-push or automatic update mechanism.
4. **Removal.** Uninstall takes the state lock to avoid a concurrent apply,
   first stops and disables its owned timer, then restores the wallpaper if a
   backup exists, and after that removes owned unit files, reloads systemd,
   removes only files marked as owned by Coinpaper Lite (launcher, desktop
   entry and application directory), and handles the managed virtualenv. If
   stopping the timer or restoring the wallpaper fails, uninstall aborts
   before removing the application, unit files and backup so the user can
   retry. `--purge` and `--remove-venv` are explicit opt-ins;
   `--remove-venv` requires interactive confirmation. For each of the
   configuration, state and cache paths, `--purge` skips absent paths, skips
   symlinked paths (including dangling links) without removing them, unlinks a
   regular file, and recursively removes a directory; it skips a directory
   when the metadata records an absolute virtualenv path that still exists
   and is equal to or inside that directory. `--purge` does not remove the
   virtualenv itself; data and the managed virtualenv are kept by default.

## Known limitations

- There is no privilege separation or sandbox around the application or its
  user service; compromise of the user account, a malicious `PATH` entry, a
  malicious installed Python/PySide6 package or a local process with the same
  user rights can affect the application and its files.
- The user systemd units are not hardened with sandboxing/resource directives.
- Release integrity depends on verifying `SHA256SUMS` obtained through a
  trusted channel; there is no signature verification in the installer.
- PySide6 is pinned by version but pip downloads are not hash-pinned; trust in
  the configured package index, proxy, CA store and PyPI infrastructure is
  assumed when a virtualenv is created.
- Public exchange APIs are not authenticated and price data is not signed.
  Transport uses HTTPS with default certificate validation, but manipulated
  or unavailable market data can produce stale or incorrect quotes; the app
  validates structure/numeric bounds and fails over or uses cache rather than
  executing response content.
- The clock-skew hint is heuristic (based on exchange `Date`/`Age` headers),
  can produce a false hint when responses are stale or lack `Age`, and never
  changes the system clock itself.
- Local configuration, backups, images, statistics and caches are not
  encrypted; mode protections rely on the OS account and parent-directory
  permissions. Wallpaper backup values and local paths may be visible to
  processes running as the same user or to anyone who can read those files.
- Virtualenv removal revalidates the marker (regular file, not symlink),
  the previously loaded in-memory metadata, directory identity and safety
  rules after confirmation and immediately before `shutil.rmtree(path)`, but
  deletion remains path-based. A
  short race window remains between that final validation and the start of
  recursive deletion, during which another process with the same user rights
  could replace the path or alter directory contents; deletion is not
  descriptor-relative, and the contents of an otherwise unchanged directory
  are not inventoried beforehand. A failure during recursive deletion can also
  leave a partially removed directory.
- External desktop tools and concurrent edits to desktop settings or LXQt
  `settings.conf` are outside the application's locking; the application
  checks results and preserves the backup on errors, but cannot prevent
  another process from changing those files.
- There is no automatic security update channel. Users must update manually
  from trusted release artifacts.

## Reporting security issues

This repository currently publishes no dedicated security contact address,
response-time commitment or support SLA. A vulnerability-reporting procedure
is pending approval by the project owner; until one is published, do not
assume a private reporting channel exists and avoid posting exploit details
publicly.
