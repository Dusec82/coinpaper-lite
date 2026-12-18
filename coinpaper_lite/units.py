"""Generate systemd user service and timer units for periodic refreshes."""
import os
from pathlib import Path

from .adapters import AdapterError, detect_desktop
from .util import atomic_write


def _exec_arg(value):
    value = str(value)
    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise OSError("launcher path contains control characters")
    value = value.replace("%", "%%").replace("$", "$$")
    if any(char.isspace() or char in "\"'\\" for char in value):
        value = '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return value


def service_unit(launcher, detected_desktop=None):
    lines = [
        "[Unit]",
        "Description=Coinpaper Lite static wallpaper refresh",
        "After=graphical-session.target",
        "",
        "[Service]",
        "Type=oneshot",
    ]
    if detected_desktop:
        lines.append("Environment=XDG_CURRENT_DESKTOP=" + detected_desktop)
    lines.append("ExecStart=" + _exec_arg(launcher) + " apply")
    return "\n".join(lines) + "\n"


def timer_unit(interval_minutes):
    return "\n".join([
        "[Unit]",
        "Description=Periodic Coinpaper Lite wallpaper refresh",
        "",
        "[Timer]",
        "OnActiveSec=15s",
        f"OnUnitActiveSec={interval_minutes}min",
        "AccuracySec=30s",
        "Unit=coinpaper-lite.service",
        "",
        "[Install]",
        "WantedBy=timers.target",
        "",
    ])


def write_units(paths, config, launcher, env=None):
    env = os.environ if env is None else env
    directory = paths.config_home / "systemd/user"
    directory.mkdir(parents=True, exist_ok=True)
    detected = None
    if config["desktop"] == "auto":
        try:
            detected = detect_desktop(env)
        except AdapterError:
            detected = None
    service = directory / "coinpaper-lite.service"
    timer = directory / "coinpaper-lite.timer"
    atomic_write(service, service_unit(launcher, detected).encode(), mode=0o644)
    atomic_write(timer, timer_unit(config["interval_minutes"]).encode(), mode=0o644)
    return service, timer
