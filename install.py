"""Install or remove Coinpaper Lite in the current user's home directory."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from coinpaper_lite import service
from coinpaper_lite.adapters import AdapterError
from coinpaper_lite.config import ConfigError, DEFAULTS, Paths, load, normalize, save
from coinpaper_lite.units import write_units


def _data_dir(env):
    base = env.get("XDG_DATA_HOME")
    if base and os.path.isabs(base):
        home = Path(base)
    else:
        home = Path(env.get("HOME") or str(Path.home())) / ".local/share"
    return home / "coinpaper-lite"


def _bin_dir(env):
    home = Path(env.get("HOME") or str(Path.home()))
    return home / ".local/bin"


def _copy_package(staging):
    shutil.copytree(ROOT / "coinpaper_lite", staging / "coinpaper_lite",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    launcher = staging / "coinpaper-lite"
    shutil.copy2(ROOT / "coinpaper-lite", launcher)
    launcher.chmod(0o755)
    shutil.copy2(ROOT / "LICENSE", staging / "LICENSE")
    return launcher


def _swap_package(data_dir, staging):
    old = None
    if data_dir.exists():
        if data_dir.is_symlink() or not data_dir.is_dir():
            raise OSError(f"refusing to replace {data_dir}")
        old = data_dir.with_name(data_dir.name + ".old")
        if old.exists():
            shutil.rmtree(old)
        data_dir.rename(old)
    try:
        staging.rename(data_dir)
    except BaseException:
        if old is not None and not data_dir.exists():
            old.rename(data_dir)
        raise
    if old is not None:
        shutil.rmtree(old)


def _systemctl(args, env):
    try:
        return subprocess.run(["systemctl", "--user", *args], env=env,
                              capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None


def install(args, env):
    paths = Paths.from_env(env)
    data_dir = _data_dir(env)
    bin_dir = _bin_dir(env)
    data_dir.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".coinpaper-lite.", dir=data_dir.parent))
    try:
        launcher = _copy_package(staging)
        if paths.config_file.exists():
            config = load(paths)
        else:
            config = normalize(dict(DEFAULTS))
            save(paths, config)
        service_file, timer_file = write_units(paths, config, data_dir / "coinpaper-lite", env)
        _swap_package(data_dir, staging)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    bin_dir.mkdir(parents=True, exist_ok=True)
    link = bin_dir / "coinpaper-lite"
    target = data_dir / "coinpaper-lite"
    if link.is_symlink() or link.exists():
        if link.is_symlink() and link.resolve() == target.resolve():
            pass
        elif args.force:
            link.unlink()
        else:
            raise OSError(f"refusing to overwrite {link} (use --force)")
    if not link.is_symlink():
        link.symlink_to(target)
    print(f"Installed {data_dir}")
    print(f"Configuration {paths.config_file}")
    print(f"Units {service_file} {timer_file}")
    if args.enable:
        result = _systemctl(["daemon-reload"], env)
        if result is not None and result.returncode == 0:
            result = _systemctl(["enable", "--now", "coinpaper-lite.timer"], env)
        if result is None or result.returncode != 0:
            detail = "" if result is None else (result.stderr or result.stdout).strip()
            print("coinpaper-lite: warning: could not enable systemd timer" +
                  (": " + detail if detail else ""), file=sys.stderr)
            return 1
        print("Enabled coinpaper-lite.timer")
    else:
        print("Next: coinpaper-lite apply")
        print("Then: systemctl --user enable --now coinpaper-lite.timer")
    return 0


def uninstall(args, env):
    paths = Paths.from_env(env)
    data_dir = _data_dir(env)
    bin_dir = _bin_dir(env)
    if service.backup_path(paths).exists():
        try:
            record = service.restore(paths, env=env)
            print("Restored previous wallpaper via " + record["desktop"])
        except (service.ServiceError, AdapterError) as error:
            print("coinpaper-lite: error: cannot restore wallpaper: " + str(error), file=sys.stderr)
            return 1
    unit_dir = paths.config_home / "systemd/user"
    units = [unit_dir / "coinpaper-lite.service", unit_dir / "coinpaper-lite.timer"]
    if not args.no_systemctl and any(path.exists() for path in units):
        _systemctl(["disable", "--now", "coinpaper-lite.timer"], env)
        _systemctl(["daemon-reload"], env)
    for path in units:
        path.unlink(missing_ok=True)
    link = bin_dir / "coinpaper-lite"
    if link.is_symlink() and link.resolve() == (data_dir / "coinpaper-lite").resolve():
        link.unlink()
    elif link.exists():
        print(f"Kept {link} because it does not point to {data_dir}", file=sys.stderr)
    if data_dir.exists():
        shutil.rmtree(data_dir)
    print("Removed Coinpaper Lite application and timer units")
    print("Configuration and measurements remain in " +
          str(paths.config_file.parent) + " and " + str(paths.state_dir))
    return 0


def units_only(args, env):
    paths = Paths.from_env(env)
    config = load(paths)
    data_dir = _data_dir(env)
    service_file, timer_file = write_units(paths, config, data_dir / "coinpaper-lite", env)
    print(service_file)
    print(timer_file)
    return 0


def main(argv=None, env=None):
    env = os.environ if env is None else env
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--enable", action="store_true", help="enable the systemd user timer")
    parser.add_argument("--uninstall", action="store_true", help="restore and remove Lite")
    parser.add_argument("--units-only", action="store_true", help="rewrite timer units from config")
    parser.add_argument("--force", action="store_true", help="replace an existing bin file")
    parser.add_argument("--no-systemctl", action="store_true", help="skip systemctl calls")
    args = parser.parse_args(argv)
    try:
        if args.uninstall:
            return uninstall(args, env)
        if args.units_only:
            return units_only(args, env)
        return install(args, env)
    except (ConfigError, OSError, shutil.Error) as error:
        print("coinpaper-lite: error: " + str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
