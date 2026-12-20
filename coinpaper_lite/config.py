"""Configuration schema and XDG paths for Coinpaper Lite."""
from dataclasses import dataclass
import json
import os
from pathlib import Path

from .util import atomic_write

SCENES = ("Aurora", "Landscape", "Zen", "Terminal", "Blueprint")
ASSETS = ("BTC", "ETH", "SOL")
PERIODS = ("1H", "24H", "7D", "30D")
DESKTOPS = ("auto", "gnome", "cinnamon", "mate", "xfce", "lxqt")
LANGUAGES = ("auto", "ru", "en")
MAX_CONFIG_BYTES = 65536
MAX_PIXELS = 7680 * 4320

DEFAULTS = {
    "scene": "Aurora",
    "symbol": "BTC",
    "period": "24H",
    "city": "Moscow",
    "width": 1920,
    "height": 1080,
    "interval_minutes": 5,
    "desktop": "auto",
    "language": "auto",
}


class ConfigError(ValueError):
    pass


def xdg_dir(env, key, fallback):
    env = os.environ if env is None else env
    value = env.get(key, "")
    if value and os.path.isabs(value):
        return Path(value)
    home = env.get("HOME") or str(Path.home())
    return Path(home) / fallback


@dataclass(frozen=True)
class Paths:
    config_home: Path
    state_home: Path
    cache_home: Path

    @classmethod
    def from_env(cls, env=None):
        return cls(
            xdg_dir(env, "XDG_CONFIG_HOME", ".config"),
            xdg_dir(env, "XDG_STATE_HOME", ".local/state"),
            xdg_dir(env, "XDG_CACHE_HOME", ".cache"),
        )

    @property
    def config_dir(self):
        return self.config_home / "coinpaper-lite"

    @property
    def config_file(self):
        return self.config_dir / "config.json"

    @property
    def state_dir(self):
        return self.state_home / "coinpaper-lite"

    @property
    def cache_dir(self):
        return self.cache_home / "coinpaper-lite"


def normalize(data, *, partial=False):
    if not isinstance(data, dict):
        raise ConfigError("configuration must be a JSON object")
    unknown = sorted(set(data) - set(DEFAULTS))
    if unknown:
        raise ConfigError("unknown configuration option: " + unknown[0])
    merged = dict(DEFAULTS)
    if partial:
        merged.update(data)
    else:
        missing = sorted(set(DEFAULTS) - set(data))
        if missing:
            raise ConfigError("missing configuration option: " + missing[0])
        merged.update(data)
    for key in ("scene", "symbol", "period"):
        allowed = {"scene": SCENES, "symbol": ASSETS, "period": PERIODS}[key]
        if not isinstance(merged[key], str) or merged[key] not in allowed:
            raise ConfigError(f"invalid {key}: {merged[key]!r}")
    city = merged["city"]
    if not isinstance(city, str):
        raise ConfigError("city must be a string")
    city = city.strip()
    if not 1 <= len(city) <= 80 or any(ord(c) < 32 or ord(c) == 127 for c in city):
        raise ConfigError("city must contain 1 to 80 printable characters")
    merged["city"] = city
    for key, lower, upper in (("width", 320, 7680), ("height", 320, 7680),
                              ("interval_minutes", 1, 1440)):
        value = merged[key]
        if type(value) is not int or not lower <= value <= upper:
            raise ConfigError(f"{key} must be an integer from {lower} to {upper}")
    if merged["width"] * merged["height"] > MAX_PIXELS:
        raise ConfigError(
            f"image area must not exceed {MAX_PIXELS} pixels")
    if not isinstance(merged["desktop"], str) or merged["desktop"] not in DESKTOPS:
        raise ConfigError("invalid desktop: use auto or one of " + ", ".join(DESKTOPS[1:]))
    if not isinstance(merged["language"], str) or merged["language"] not in LANGUAGES:
        raise ConfigError("invalid language: use auto, ru or en")
    return {key: merged[key] for key in DEFAULTS}


def encode(data):
    return (json.dumps(normalize(data), indent=2, ensure_ascii=False) + "\n").encode()


def load(paths):
    if paths.config_dir.is_symlink():
        raise ConfigError(
            "refusing symlinked configuration directory: " + str(paths.config_dir))
    try:
        raw = paths.config_file.read_bytes()
    except FileNotFoundError:
        raise ConfigError(f"configuration not found: {paths.config_file} (run init)") from None
    except OSError as error:
        raise ConfigError(f"cannot read configuration: {error}") from None
    if len(raw) > MAX_CONFIG_BYTES:
        raise ConfigError("configuration file is too large")
    try:
        data = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        raise ConfigError("configuration is not valid JSON") from None
    return normalize(data, partial=True)


def save(paths, config):
    if paths.config_dir.is_symlink():
        raise ConfigError(
            "refusing symlinked configuration directory: " + str(paths.config_dir))
    atomic_write(paths.config_file, encode(config), mode=0o644)


def language(config, env=None):
    if config["language"] in ("ru", "en"):
        return config["language"]
    env = os.environ if env is None else env
    locale = env.get("LC_ALL") or env.get("LC_MESSAGES") or env.get("LANG") or ""
    return "ru" if locale.lower().startswith("ru") else "en"
