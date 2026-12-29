# Coinpaper Lite — Privacy

This document describes the data flow of Coinpaper Lite `0.1.0-beta.5` with
its bundled Coinpaper Core v0.1.6. It covers the installed application, not the
development scripts or GitHub Actions workflows in the source repository.

## Summary

- Coinpaper Lite has no accounts, credentials, telemetry, analytics, crash
  reporting, advertising identifiers or update checks.
- The application contacts public cryptocurrency exchanges only to obtain
  public OHLC price history for the selected pair. The chosen city and its
  coordinates are never sent over the network.
- The installation script contacts a Python package index only when it needs to
  install PySide6 6.12.1 into a user virtualenv.
- Configuration, settings, rendered images, wallpaper backups, statistics and
  quote caches are stored locally in the user's XDG directories.

## External services and transmitted data

### Exchange quote endpoints

Coinpaper Core requests public market data over HTTPS:

| Exchange | Endpoint | Data sent |
|---|---|---|
| Coinbase | `https://api.exchange.coinbase.com/products/{SYMBOL}-USD/candles?granularity={STEP}` | `SYMBOL` (BTC, ETH or SOL), `granularity` in seconds, and Unix `start`/`end` bounds |
| Kraken | `https://api.kraken.com/0/public/OHLC?pair={PAIR}&interval={MINUTES}` | pair (`XBTUSD`/`ETHUSD`/`SOLUSD`), candle interval in minutes |
| Bitstamp | `https://www.bitstamp.net/api/v2/ohlc/{pair}/?step={SECONDS}&limit={COUNT}` | pair (`btcusd`, `ethusd` or `solusd`), step in seconds and candle count |

The requests are HTTP `GET` requests with an empty body. They include the
static `User-Agent: Coinpaper-Core/0.1.6` header and normal HTTP/TLS metadata
such as the source IP address and standard protocol headers. No API keys,
cookies, account names, device identifiers, city names, coordinates,
configuration files or usage statistics are sent. `urlopen` uses the system
trust store and honors the usual proxy environment variables when set.

The responses contain public candle data and HTTP headers. Coinpaper Lite reads
the `Date` and `Age` response headers to detect an incorrect computer clock and
show a local diagnostic hint; it does not send these values anywhere.

Exchange order is fixed: Coinbase, then Kraken, then Bitstamp on failure. A
valid snapshot from one exchange wins; data from different exchanges is never
combined. Candle counts and validity checks are applied locally before data is
rendered.

### Dependency installation

When Coinpaper Lite creates a user virtualenv or updates its Python packages,
it runs the user's `pip` from that virtualenv:

```text
python -m pip install --disable-pip-version-check PySide6==6.12.1
```

This contacts the package index configured for that `pip` (PyPI by default)
and downloads the PySide6 6.12.1 distribution together with the dependencies
listed in its package metadata for the selected Python and platform. The exact
set of downloaded wheels is determined by PySide6 6.12.1 package metadata and
pip resolution. As with any pip invocation, the index and proxy see normal
package-manager request metadata, including the source IP and standard HTTP
headers. Coinpaper Lite adds no credentials or telemetry to this download. The
installer prints the target path and never uses `sudo` or installs system
packages.

The default `./install.sh` avoids this download when the Python running the
installer already has PySide6 **6.12.1**. If another PySide6 version is present
in that interpreter, the installer creates a virtualenv and installs 6.12.1
there. Passing `--python PATH` uses that interpreter without downloading when
it can import PySide6 (the installer warns if its version differs from
6.12.1). `--setup-venv` and `--venv-dir` request a virtualenv explicitly, and a
complete managed virtualenv with PySide6 6.12.1 is reused without `pip`.

### No other services

City search and validation use the bundled offline SQLite database
`coinpaper_lite/core/data/cities.db`. Sun, Moon, seasons and sky calculations
are local. The application does not use geolocation, IP lookup, maps, weather,
fonts, news, social networks, remote logging or update-check services.

## Network request frequency

The application has no resident network loop. A user systemd timer runs
`coinpaper-lite apply` as a short-lived process:

- the default update interval is 5 minutes; the configured interval can be
  from 1 to 1440 minutes;
- the timer activates 15 seconds after being enabled (`OnActiveSec=15s`) and
  then fires after the configured interval (`OnUnitActiveSec`), with
  `AccuracySec=30s`;
- each cycle attempts at most one request per exchange, sequentially until one
  returns a valid snapshot (up to three requests if all fail);
- request timeouts are 5 seconds for Coinbase and Kraken and 8 seconds for
  Bitstamp.

The same quote refresh can also be triggered by a manual `coinpaper-lite
apply`, by `coinpaper-lite render` unless `--offline` is passed, by saving
settings in the settings window (which runs `apply`), by the first apply of
`./install.sh` (or `python3 install.py --apply`). `restore`, `status`, `stats`,
`init`, `units`, `uninstall`, `apply --offline` and `render --offline` make no
quote-network requests; `python3 install.py` without `--apply` also performs no
quote refresh.

If a refresh fails, a valid local cache is used and the rendered frame is
marked stale after 15 minutes; the previous wallpaper is left unchanged when
no usable snapshot exists. A clock-skew diagnostic does not change the system
clock.

## Location and selected city

The city is chosen manually in `config.json`, the CLI or the settings window.
The default is `Moscow` when no configuration exists. The settings window
enables the city field only for the Landscape scene, but the saved city value
is retained for other scenes.

The city name is normalized and resolved against the local `cities.db` index;
the selected record supplies latitude, longitude, time zone and climate data
to the local Qt Quick renderer for the Landscape scene. This information is
never included in HTTP requests. Coinpaper Lite performs no GPS, network or
IP-based location detection.

## Local storage

Paths follow the user's XDG variables (`XDG_CONFIG_HOME`, `XDG_STATE_HOME`,
`XDG_CACHE_HOME`, `XDG_DATA_HOME`); the defaults are shown below. Directories
created by the application use user-only permissions (mode `0700` where
explicitly set); file permissions depend on the item as noted.

| Path | Contents | Permissions / retention |
|---|---|---|
| `~/.config/coinpaper-lite/config.json` | Selected scene, symbol, period, city, width, height, interval, desktop mode and language | Mode `0644`; kept by default on uninstall, removed by `--purge` |
| `~/.local/state/coinpaper-lite/current.png` | Last rendered wallpaper image | Mode `0644`; overwritten on each successful cycle; kept by default, removed by `--purge` |
| `~/.local/state/coinpaper-lite/last.json` | Metadata of the last successful apply (scene, symbol, period, city, size, desktop, quote source/exchange/end/staleness, image hash, timings) | Mode `0644`; removed by `restore`/successful uninstall; kept by default otherwise |
| `~/.local/state/coinpaper-lite/backup.json` | Previous wallpaper snapshot: desktop-specific wallpaper keys, raw values and selected wallpaper paths (for LXQt, wallpaper-related `[Desktop]` keys and symlink target information) | Mode `0600`; kept until a successful `restore`/uninstall, or kept on failure for safety |
| `~/.local/state/coinpaper-lite/stats.jsonl` and `stats.jsonl.1` | Local cycle measurements and errors: scene/symbol/period/city/size/interval, desktop, quote exchange/source/end, image hash, CPU/RSS/timing, error text | Created with the process umask (normally readable by the user; directory is `0700`); rotated at 1 MiB, one previous file kept; kept by default, removed by `--purge` |
| `~/.local/state/coinpaper-lite/apply.lock` | Empty lock file coordinating apply/restore/uninstall | Small local file; directory `0700`; kept with state unless purged |
| `~/.local/state/coinpaper-lite/.render-*` | Temporary render directory and frame during a cycle | Removed after the cycle, including on render failure |
| `~/.cache/coinpaper-lite/*.json` | Cached public quote snapshots (for example `btc.json`, `eth-7d.json`) with symbol, period, exchange, end time and OHLC bars | Created by `NamedTemporaryFile` (`0600`); overwritten atomically on a newer valid snapshot; invalid/future snapshots are ignored; no automatic expiry; kept by default, removed by `--purge` |
| `~/.cache/coinpaper-lite/*.lock`, `.publish.lock` | Coordination files for quote cache refresh/publish | Small local files; no user data beyond coordination |
| `~/.local/share/coinpaper-lite/` | Installed application package, launcher, `LICENSE` and `install.json` (version, Python path, virtualenv path, managed-venv flag and install timestamp) | User application directory (`0700` when created by staging); removed by uninstall |
| `~/.local/share/coinpaper-lite-venv/` | Optional user virtualenv with PySide6 6.12.1 and marker `.coinpaper-lite-venv` (managed-by, PySide6 version, state, tainted flag) | Kept by default on uninstall; removed only by explicit confirmed `--remove-venv`; `--purge` does not remove it |
| `~/.local/bin/coinpaper-lite` | Symlink to the installed launcher | Removed by uninstall when it points to the application |
| `~/.local/share/applications/coinpaper-lite-settings.desktop` | Desktop launcher for the settings window | Removed by uninstall if still owned by Coinpaper Lite |
| `~/.config/systemd/user/coinpaper-lite.service`, `coinpaper-lite.timer` | User service and timer units | Mode `0644`; removed by uninstall when owned by Coinpaper Lite |

Paths marked as removed by `--purge` are subject to the skip conditions
described under [Retention and deletion](#retention-and-deletion).

`coinpaper-lite render` without `--output` writes `preview.png` in the state
directory. Temporary files used by `pip`, Qt or the operating system during
installation/rendering may appear under the system temporary directory or the
user's pip cache according to those tools' normal behavior; Coinpaper Lite does
not upload them.

The systemd user journal can contain the service's stdout/stderr (for example
error messages from a timer run). Journal retention is controlled by the
user's systemd/journald configuration, not by Coinpaper Lite.

## Retention and deletion

- There is no automatic expiry for `config.json`, `backup.json`, statistics or
  quote cache files. Quote cache files are overwritten by newer valid
  snapshots, `current.png` is overwritten each successful cycle, and
  `stats.jsonl` rotates to `stats.jsonl.1` at 1 MiB keeping only one previous
  file.
- `coinpaper-lite restore` (or `restore` through `coinpaper-lite`) restores the
  saved wallpaper and removes `backup.json` and `last.json`; configuration,
  `current.png`, statistics and quote cache remain.
- `./uninstall.sh` / `coinpaper-lite uninstall` stops and disables the owned
  user timer first, then restores the wallpaper if a backup exists, then
  removes owned unit files, the application, launcher symlink and desktop
  entry. By default it keeps `config.json`, the state directory (including
  `current.png`, statistics and lock file) and the quote cache, and keeps the
  installer-managed virtualenv.
- `coinpaper-lite uninstall --purge` removes the configuration, state and cache
  paths after the application and owned units are handled. For each of these
  three paths: an absent path is skipped; a path that is a symbolic link
  (including a dangling link) is skipped and left untouched; a regular file is
  unlinked; a directory is removed recursively. If the installation metadata
  records an absolute virtualenv path that still exists and equals or lies
  inside one of these directories, that directory is skipped to preserve the
  virtualenv. `--purge` never removes the virtualenv itself; if
  `--remove-venv` has already removed it before purge, the path no longer
  exists and this skip condition does not apply.
- `coinpaper-lite uninstall --remove-venv` removes the installer-managed
  virtualenv only after an explicit warning and affirmative confirmation and
  only if it passes ownership/path checks; `--keep-venv` is accepted for
  compatibility and keeps it. `--keep-venv` and `--remove-venv` together are
  rejected.
- Failed installs/updates may leave a partially created or tainted virtualenv
  by design (its path is reported) and clean up temporary staging files;
  incomplete/tainted virtualenvs are preserved rather than deleted
  automatically. You can remove such a directory manually after checking its
  path.
- Removing `~/.cache/pip` or systemd journal entries is outside Coinpaper
  Lite's control.

## Telemetry

None. The application contains no telemetry, analytics, crash reporting,
advertising or unique identifiers, and it performs no automatic update checks.
The `stats.jsonl` measurements and error messages stay on the local machine.
The only outbound traffic is the public exchange quote requests described
above and the pip dependency download when installing PySide6.
