"""Validate, save and apply settings changed in the desktop window."""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

from .config import ConfigError, Paths, normalize, save, xdg_dir
from .units import write_units
from .util import atomic_write

ROOT = Path(__file__).resolve().parent
CORE = ROOT / "core"


class SettingsError(RuntimeError):
    pass


def _core_cities():
    core = str(CORE)
    if core not in sys.path:
        sys.path.insert(0, core)
    from scripts import cities
    return cities


def find_city(city):
    """Resolve an exact name or alias to a city record and canonical name."""
    text = city.strip()
    cities = _core_cities()
    key = cities.normalize(text)
    if not key:
        raise ConfigError("city not found in offline index: " + text)
    try:
        with closing(sqlite3.connect(
                cities.DATABASE.as_uri() + "?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            row = db.execute("""
                SELECT c.id, c.name, c.country, c.region, c.lat, c.lon, c.timezone, c.climate
                FROM names JOIN cities AS c ON c.id = names.city
                WHERE names.key = ?
                ORDER BY c.population DESC, c.id LIMIT 1
            """, (key,)).fetchone()
    except sqlite3.Error as error:
        raise ConfigError("cannot read city index: " + str(error)) from None
    if row is None:
        raise ConfigError("city not found in offline index: " + text)
    return dict(row)


def validate_city(city):
    return find_city(city)["name"]


def normalize_settings(data):
    config = normalize(data)
    config["city"] = validate_city(config["city"])
    return config


def launcher_path(env=None):
    env = os.environ if env is None else env
    installed = xdg_dir(env, "XDG_DATA_HOME", ".local/share") / "coinpaper-lite" / "coinpaper-lite"
    if installed.is_file() and os.access(installed, os.X_OK):
        return installed
    wrapper = Path(__file__).resolve().parents[1] / "coinpaper-lite"
    if wrapper.is_file() and os.access(wrapper, os.X_OK):
        return wrapper
    return Path(sys.argv[0]).resolve()


def _systemctl(args, env):
    try:
        result = subprocess.run(["systemctl", "--user", *args], env=env,
                                capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as error:
        return False, str(error)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()
        return False, detail or f"systemctl exited with {result.returncode}"
    return True, None


TIMER_DISABLED_STATES = {"disabled", "masked", "masked-runtime", "indirect"}
TIMER_INACTIVE_STATES = {"inactive", "failed"}


def _systemctl_state(args, env, known_false_states):
    ok, detail = _systemctl(args, env)
    if ok:
        return True
    lines = [line.strip().lower() for line in str(detail or "").splitlines()
             if line.strip()]
    if lines and lines[0] in known_false_states:
        return False
    return None


def _run_apply(launcher, env, timeout):
    try:
        result = subprocess.run(
            [str(launcher), "apply", "--json"], env=env,
            capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as error:
        return {"status": "error", "error": str(error)}
    output = result.stdout.strip()
    if output:
        try:
            record = json.loads(output)
        except ValueError:
            record = None
        if isinstance(record, dict):
            return record
    detail = (result.stderr or result.stdout).strip()
    return {"status": "error",
            "error": detail or f"apply exited with {result.returncode}"}


def _snapshot_files(paths):
    unit_dir = paths.config_home / "systemd/user"
    targets = [paths.config_file, unit_dir / "coinpaper-lite.service",
               unit_dir / "coinpaper-lite.timer"]
    snapshot = {}
    for path in targets:
        try:
            if path.is_symlink():
                snapshot[path] = ("symlink", os.readlink(path))
            elif path.is_file():
                snapshot[path] = (path.read_bytes(), path.stat().st_mode & 0o777)
            else:
                snapshot[path] = None
        except OSError:
            snapshot[path] = None
    return snapshot


def _restore_files(snapshot):
    errors = []
    for path, saved in snapshot.items():
        try:
            if saved is None:
                if path.is_file() or path.is_symlink():
                    path.unlink()
            elif (isinstance(saved, tuple) and len(saved) == 2
                    and saved[0] == "symlink"):
                if path.is_dir() and not path.is_symlink():
                    errors.append(f"{path}: cannot restore symlink over directory")
                    continue
                if path.is_symlink() or path.is_file():
                    path.unlink()
                path.symlink_to(saved[1])
            else:
                data, mode = saved
                if path.is_symlink():
                    path.unlink()
                atomic_write(path, data, mode=mode)
        except OSError as error:
            errors.append(f"{path}: {error}")
    return errors


def save_settings(env=None, data=None, *, launcher=None, systemctl=True,
                  apply=True, timeout=180):
    env = os.environ if env is None else env
    paths = Paths.from_env(env)
    config = normalize_settings(data)
    chosen = Path(launcher).expanduser() if launcher else launcher_path(env)
    if not chosen.is_absolute():
        chosen = chosen.resolve()
    timer_was_enabled = None
    timer_was_active = None
    if systemctl:
        timer_was_enabled = _systemctl_state(
            ["is-enabled", "coinpaper-lite.timer"], env, TIMER_DISABLED_STATES)
        if timer_was_enabled is None:
            raise SettingsError(
                "cannot determine current state of coinpaper-lite.timer "
                "(systemctl is-enabled failed or timed out); no changes made")
        timer_was_active = _systemctl_state(
            ["is-active", "coinpaper-lite.timer"], env, TIMER_INACTIVE_STATES)
        if timer_was_active is None:
            raise SettingsError(
                "cannot determine current state of coinpaper-lite.timer "
                "(systemctl is-active failed or timed out); no changes made")
    snapshot = _snapshot_files(paths)
    try:
        save(paths, config)
        service_file, timer_file = write_units(paths, config, chosen, env)
    except BaseException as error:
        rollback_errors = _restore_files(snapshot)
        if rollback_errors:
            raise SettingsError(
                f"cannot save settings: {error}; rollback failed: "
                + "; ".join(rollback_errors)) from error
        raise
    result = {
        "config": config,
        "service": str(service_file),
        "timer": str(timer_file),
        "systemd": {"reloaded": False, "enabled": False, "restarted": False,
                    "error": None},
        "apply": None,
    }
    if systemctl:
        steps = (
            ("reloaded", ["daemon-reload"]),
            ("enabled", ["enable", "coinpaper-lite.timer"]),
            ("restarted", ["restart", "coinpaper-lite.timer"]),
        )
        failed_step = None
        failure = None
        enable_attempted = False
        restart_attempted = False
        for key, args in steps:
            if key == "enabled":
                enable_attempted = True
            elif key == "restarted":
                restart_attempted = True
            ok, error = _systemctl(args, env)
            result["systemd"][key] = ok
            if not ok:
                result["systemd"]["error"] = error
                failed_step = key
                failure = error
                break
        if failure is not None:
            file_rollback_errors = _restore_files(snapshot)
            systemd_rollback_errors = []
            if result["systemd"]["reloaded"]:
                if not timer_was_enabled and enable_attempted:
                    ok, error = _systemctl(["disable", "coinpaper-lite.timer"], env)
                    if not ok:
                        systemd_rollback_errors.append("disable: " + str(error))
                if not timer_was_active and restart_attempted:
                    ok, error = _systemctl(["stop", "coinpaper-lite.timer"], env)
                    if not ok:
                        systemd_rollback_errors.append("stop: " + str(error))
                ok, error = _systemctl(["daemon-reload"], env)
                if not ok:
                    systemd_rollback_errors.append("daemon-reload: " + str(error))
                if timer_was_active:
                    ok, error = _systemctl(["start", "coinpaper-lite.timer"], env)
                    if not ok:
                        systemd_rollback_errors.append("start: " + str(error))
            if file_rollback_errors:
                restore_status = (
                    "failed to restore configuration and units: "
                    + "; ".join(file_rollback_errors))
            else:
                restore_status = "configuration and units restored"
            message = (
                f"systemd timer update failed at {failed_step}: {failure}; "
                + restore_status)
            if systemd_rollback_errors:
                message += (" (systemd rollback warning: "
                            + "; ".join(systemd_rollback_errors) + ")")
            raise SettingsError(message)
    if apply:
        result["apply"] = _run_apply(chosen, env, timeout)
    return result
