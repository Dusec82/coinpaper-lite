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
from coinpaper_lite.config import ConfigError, Paths, load


def run_check(args, env):
    from coinpaper_lite import diagnostics, i18n
    paths = Paths.from_env(env)
    config = None
    try:
        config = load(paths)
    except (ConfigError, OSError):
        config = None
    report = diagnostics.run_checks(
        env, paths, python=args.python,
        setup_venv_requested=args.setup_venv,
        venv_dir=args.venv_dir, config=config)
    if args.json:
        print(report.to_json())
    else:
        lang = i18n.resolve_language(config, env)
        diagnostics.render_report(
            report, lang=lang, output=print, context="check")
    return report.exit_code


def build_parser(lang=None, env=None):
    from coinpaper_lite import i18n
    lang = lang or i18n.resolve_cli_language(
        os.environ if env is None else env)
    text = lambda key: i18n.tr(lang, key)
    parser = i18n.LocalizedArgumentParser(
        description=text("cli.install.description"),
        lang=lang)
    parser.add_argument(
        "--version", action="version",
        version="coinpaper-lite " + __version__,
        help=text("cli.option.version"))
    diagnostics = parser.add_argument_group(
        text("cli.install.group.diagnostics"))
    diagnostics.add_argument(
        "--check", action="store_true",
        help=text("cli.install.check"))
    diagnostics.add_argument(
        "--json", action="store_true",
        help=text("cli.install.json"))
    python_group = parser.add_argument_group(
        text("cli.install.group.python"))
    python_group.add_argument(
        "--python", metavar="PATH",
        help=text("cli.install.python"))
    python_group.add_argument(
        "--setup-venv", action="store_true",
        help=text("cli.install.setup_venv"))
    python_group.add_argument(
        "--venv-dir", metavar="PATH",
        help=text("cli.install.venv_dir"))
    install_group = parser.add_argument_group(
        text("cli.install.group.install"))
    install_group.add_argument(
        "--auto-config", action="store_true",
        help=text("cli.install.auto_config"))
    install_group.add_argument(
        "--enable", action="store_true",
        help=text("cli.install.enable"))
    install_group.add_argument(
        "--apply", action="store_true",
        help=text("cli.install.apply"))
    update_group = parser.add_argument_group(
        text("cli.install.group.update"))
    update_group.add_argument(
        "--force", action="store_true",
        help=text("cli.install.force"))
    update_group.add_argument(
        "--units-only", action="store_true",
        help=text("cli.install.units_only"))
    update_group.add_argument(
        "--no-systemctl", action="store_true",
        help=text("cli.option.no_systemctl"))
    removal = parser.add_argument_group(
        text("cli.install.group.removal"))
    removal.add_argument(
        "--uninstall", action="store_true",
        help=text("cli.install.uninstall"))
    removal.add_argument(
        "--keep-venv", action="store_true",
        help=text("cli.option.keep_venv"))
    removal.add_argument(
        "--remove-venv", action="store_true",
        help=text("cli.option.remove_venv"))
    removal.add_argument(
        "--purge", action="store_true",
        help=text("cli.option.purge"))
    return parser


def main(argv=None):
    from coinpaper_lite import i18n
    env = os.environ
    lang = i18n.resolve_cli_language(env)
    parser = build_parser(lang, env)
    args = parser.parse_args(argv)
    if args.json and not args.check:
        parser.error(
            i18n.tr(lang, "cli.argparse.error.json_requires_check"))
    try:
        if args.check:
            return run_check(args, env)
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
            apply=args.apply, force=args.force, no_systemctl=args.no_systemctl)
    except (installer.InstallError, ConfigError, AdapterError, OSError, shutil.Error) as error:
        lines = getattr(error, "lines", None)
        if lines:
            print(installer.ERROR_PREFIX + lines[0], file=sys.stderr)
            for line in lines[1:]:
                print(line, file=sys.stderr)
        else:
            print(installer.ERROR_PREFIX + str(error), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
