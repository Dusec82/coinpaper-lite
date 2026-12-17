"""Shared fixtures for Coinpaper Lite tests."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / "coinpaper_lite/core"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(CORE))
sys.dont_write_bytecode = True

from scripts import quotes
from coinpaper_lite.config import DEFAULTS, Paths, normalize


def make_snapshot(symbol="BTC", period="24H", trend=8, end=1720785600, exchange="Coinbase"):
    step, count = quotes.window(period, exchange)
    rng = random.Random(147)
    price = 48000
    rows = []
    for i in range(count):
        close = price + trend + rng.gauss(0, 76)
        rows.append([
            end - (count - i) * step,
            min(price, close) - rng.random() * 60,
            max(price, close) + rng.random() * 60,
            price,
            close,
            rng.random() ** 3 * 40 + 2,
        ])
        price = close
    data = quotes.snapshot(rows, end, period, exchange)
    data.update(symbol=symbol, period=period, exchange=exchange)
    return data


def make_config(**overrides):
    data = dict(DEFAULTS)
    data.update(overrides)
    return normalize(data)


def write_cache(paths, snapshot, symbol="BTC", period="24H"):
    paths.cache_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = quotes.cache_path(paths.cache_dir, symbol, period)
    target.write_text(json.dumps(snapshot, separators=(",", ":")))
    return target


def base_env(base, **extra):
    base = Path(base)
    home = base / "home"
    env = os.environ.copy()
    env.update({
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(base / "config"),
        "XDG_DATA_HOME": str(base / "data"),
        "XDG_STATE_HOME": str(base / "state"),
        "XDG_CACHE_HOME": str(base / "cache"),
        "XDG_CURRENT_DESKTOP": "GNOME",
        "GSETTINGS_BACKEND": "keyfile",
    })
    env.pop("DBUS_SESSION_BUS_ADDRESS", None)
    env.pop("GSETTINGS_SCHEMA_DIR", None)
    for key, value in extra.items():
        if value is None:
            env.pop(key, None)
        else:
            env[key] = str(value) if isinstance(value, Path) else value
    return env


@contextmanager
def environ(env):
    old = os.environ.copy()
    os.environ.clear()
    os.environ.update(env)
    try:
        yield
    finally:
        os.environ.clear()
        os.environ.update(old)


def paths_for(env):
    return Paths.from_env(env)


def run_cli(args, env, timeout=60):
    return subprocess.run(
        [sys.executable, "-B", str(ROOT / "coinpaper-lite"), *args],
        env=env, capture_output=True, text=True, timeout=timeout)


def make_schemas(directory, *, gnome=True):
    schemas = Path(directory) / "schemas"
    schemas.mkdir(parents=True, exist_ok=True)
    (schemas / "org.cinnamon.desktop.background.gschema.xml").write_text("""
<schemalist>
  <schema id="org.cinnamon.desktop.background" path="/org/cinnamon/desktop/background/">
    <key name="picture-uri" type="s"><default>''</default></key>
  </schema>
</schemalist>
""")
    (schemas / "org.mate.background.gschema.xml").write_text("""
<schemalist>
  <schema id="org.mate.background" path="/org/mate/desktop/background/">
    <key name="picture-filename" type="s"><default>''</default></key>
  </schema>
</schemalist>
""")
    if gnome:
        (schemas / "org.gnome.desktop.background.gschema.xml").write_text("""
<schemalist>
  <schema id="org.gnome.desktop.background" path="/org/gnome/desktop/background/">
    <key name="picture-uri" type="s"><default>''</default></key>
  </schema>
</schemalist>
""")
    subprocess.run(["glib-compile-schemas", str(schemas)], check=True)
    return schemas


def tempdir(test):
    directory = tempfile.TemporaryDirectory()
    test.addCleanup(directory.cleanup)
    return Path(directory.name)
