"""Validate, save and apply settings changed in the desktop window."""
import json
import os
from pathlib import Path
import subprocess
import sys

from .config import ConfigError, Paths, normalize, save, xdg_dir
from .units import write_units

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


def validate_city(city):
    text = city.strip()
    if not _core_cities().search(text):
        raise ConfigError("city not found in offline index: " + text)
    return text


def normalize_settings(data):
    config = normalize(data)
    validate_city(config["city"])
    return config


def launcher_path(env=None):
    env = os.environ if env is None else env
    installed = xdg_dir(env, "XDG_DATA_HOME", ".local/share") / "coinpaper-lite" / "coinpaper-lite"
    if installed.is_file():
        return installed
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


def save_settings(env=None, data=None, *, launcher=None, systemctl=True,
                  apply=True, timeout=180):
    env = os.environ if env is None else env
    paths = Paths.from_env(env)
    config = normalize_settings(data)
    save(paths, config)
    chosen = Path(launcher).expanduser() if launcher else launcher_path(env)
    service_file, timer_file = write_units(paths, config, chosen, env)
    result = {
        "config": config,
        "service": str(service_file),
        "timer": str(timer_file),
        "systemd": {"reloaded": False, "restarted": False, "error": None},
        "apply": None,
    }
    if systemctl:
        ok, error = _systemctl(["daemon-reload"], env)
        result["systemd"]["reloaded"] = ok
        if not ok:
            result["systemd"]["error"] = error
        else:
            ok, error = _systemctl(["try-restart", "coinpaper-lite.timer"], env)
            result["systemd"]["restarted"] = ok
            if not ok:
                result["systemd"]["error"] = error
    if apply:
        result["apply"] = _run_apply(chosen, env, timeout)
    return result
