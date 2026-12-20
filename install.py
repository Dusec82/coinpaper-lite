#!/usr/bin/env python3
"""Install, configure, apply or remove Coinpaper Lite for the current user."""
import argparse
import os
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

from coinpaper_lite import __version__, installer
from coinpaper_lite.adapters import AdapterError
from coinpaper_lite.config import ConfigError


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version="coinpaper-lite " + __version__)
    parser.add_argument("--enable", action="store_true", help="enable the systemd user timer")
    parser.add_argument("--uninstall", action="store_true", help="restore and remove Lite")
    parser.add_argument("--units-only", action="store_true", help="rewrite timer units from config")
    parser.add_argument("--force", action="store_true", help="replace an existing bin file")
    parser.add_argument("--no-systemctl", action="store_true", help="skip systemctl calls")
    parser.add_argument("--setup-venv", action="store_true",
                        help="use or create a user virtualenv with PySide6")
    parser.add_argument("--venv-dir", metavar="PATH",
                        help="use or create a virtualenv at PATH and install PySide6")
    parser.add_argument("--python", metavar="PATH",
                        help="use an interpreter that already has PySide6")
    parser.add_argument("--auto-config", action="store_true",
                        help="when creating config, detect desktop and screen resolution")
    parser.add_argument("--apply", action="store_true",
                        help="run the first wallpaper refresh after installing")
    parser.add_argument("--keep-venv", action="store_true",
                        help="keep the installer-managed virtualenv on uninstall (default)")
    parser.add_argument("--remove-venv", action="store_true",
                        help="ask for confirmation and remove the installer-managed virtualenv")
    parser.add_argument("--purge", action="store_true",
                        help="also remove config, measurements and quote cache on uninstall "
                             "(does not remove the virtualenv)")
    args = parser.parse_args(argv)
    env = os.environ
    try:
        if args.uninstall:
            return installer.uninstall(
                env, keep_venv=args.keep_venv, purge=args.purge,
                remove_venv=args.remove_venv,
                no_systemctl=args.no_systemctl)
        if args.units_only:
            return installer.units_only(env)
        return installer.install(
            env, setup_venv_requested=args.setup_venv, venv_dir=args.venv_dir,
            python=args.python, auto_config=args.auto_config, enable=args.enable,
            apply=args.apply, force=args.force)
    except (installer.InstallError, ConfigError, AdapterError, OSError, shutil.Error) as error:
        print("coinpaper-lite: error: " + str(error), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
