"""Command line interface for Coinpaper Lite."""
import argparse
import json
import os
from pathlib import Path
import sys

from . import __version__
from .adapters import AdapterError
from .config import (ASSETS, DEFAULTS, DESKTOPS, LANGUAGES, PERIODS, SCENES,
                     ConfigError, Paths, encode, load, save)
from .render import RenderError
from .service import (ServiceError, apply_cycle, backup_path, render_preview,
                      restore, stats_summary, status)
from .settings import SettingsError, launcher_path, normalize_settings


def _paths(env=None):
    return Paths.from_env(env)


def _print_json(value):
    print(json.dumps(value, indent=2, ensure_ascii=False, sort_keys=True))


def command_init(args):
    paths = _paths()
    fields = ("scene", "symbol", "period", "city", "width", "height", "desktop", "language")
    provided = any(getattr(args, field) is not None for field in fields) or args.interval is not None
    if paths.config_file.exists() and not args.force:
        if not provided:
            raise ConfigError(f"configuration already exists: {paths.config_file} (use --force)")
        data = load(paths)
    else:
        data = dict(DEFAULTS)
    for field in fields:
        value = getattr(args, field)
        if value is not None:
            data[field] = value
    if args.interval is not None:
        data["interval_minutes"] = args.interval
    config = normalize_settings(data)
    save(paths, config)
    print(f"Configuration written to {paths.config_file}")
    return 0


def command_apply(args):
    paths = _paths()
    config = load(paths)
    record = apply_cycle(config, paths, offline=args.offline)
    if args.json:
        _print_json(record)
    elif record["status"] == "ok":
        quote = record["quote"]
        print(f"Applied {config['scene']} {config['symbol']}/{config['period']} "
              f"{config['width']}x{config['height']} via {record['desktop']} "
              f"({quote['source']} {quote['exchange']}, render {record['render_ms']} ms, "
              f"total {record['total_ms']} ms)")
    elif record["status"] == "skipped":
        print("Skipped: " + record.get("reason", "busy"))
    else:
        print("coinpaper-lite: error: " + record.get("error", "apply failed"), file=sys.stderr)
    return 1 if record["status"] == "error" else 0


def command_render(args):
    paths = _paths()
    config = load(paths)
    output = Path(args.output).expanduser() if args.output else None
    result = render_preview(config, paths, output=output, offline=args.offline)
    if args.json:
        _print_json(result)
    else:
        render = result["render"]
        print(f"Rendered {result['scene']} {result['symbol']}/{result['period']} "
              f"{result['width']}x{result['height']} to {render['path']} "
              f"({render['bytes']} bytes, {render['render_ms']} ms)")
    return 0


def command_restore(args):
    paths = _paths()
    record = restore(paths)
    if args.json:
        _print_json(record)
    else:
        print("Restored previous wallpaper via " + record["desktop"])
    return 0


def command_status(args):
    paths = _paths()
    info = status(paths)
    if args.json:
        _print_json(info)
    else:
        print("config:", info["config"], "(exists)" if info["config_exists"] else "(missing)")
        print("desktop:", info.get("detected_desktop") or info.get("desktop_error", "unknown"))
        if info["backup"]:
            print(f"backup: {info['backup']['desktop']} captured at {info['backup']['captured_at']}")
        else:
            print("backup: none")
        last = info.get("last")
        if last:
            print(f"last: {last.get('applied_at')} {last.get('scene')} {last.get('symbol')}/"
                  f"{last.get('period')} {last.get('width')}x{last.get('height')}")
        else:
            print("last: none")
        print("current:", info["current"], "(exists)" if info["current_exists"] else "(missing)")
        if info["cache"]:
            print("cache:", ", ".join(info["cache"]))
    return 0


def command_stats(args):
    paths = _paths()
    interval = None
    try:
        interval = load(paths)["interval_minutes"]
    except ConfigError:
        pass
    if args.interval is not None:
        interval = args.interval
    summary = stats_summary(paths, interval_minutes=interval)
    if args.json:
        _print_json(summary)
    else:
        print(f"cycles: {summary['cycles_ok']} ok, {summary['cycles_error']} error, "
              f"{summary['cycles_skipped']} skipped, {summary['restores']} restore(s)")
        if summary["cycles_ok"]:
            print(f"mean render: {summary['mean_render_ms']} ms, "
                  f"mean total: {summary['mean_total_ms']} ms, "
                  f"mean CPU: {summary['mean_cpu_s']} s, "
                  f"peak RSS: {summary['maxrss_mib']} MiB")
            if "estimated_avg_cpu_pct_of_one_core" in summary:
                print(f"estimated average CPU at {interval} min interval: "
                      f"{summary['estimated_avg_cpu_pct_of_one_core']}% of one core")
    return 0


def command_units(args):
    from .units import write_units
    paths = _paths()
    config = load(paths)
    if args.launcher:
        launcher = Path(args.launcher).expanduser().resolve()
    else:
        launcher = Path(launcher_path(os.environ)).expanduser().resolve()
    service, timer = write_units(paths, config, launcher)
    if args.json:
        _print_json({"service": str(service), "timer": str(timer)})
    else:
        print(service)
        print(timer)
    return 0


def command_uninstall(args):
    from .installer import InstallError, uninstall
    try:
        return uninstall(os.environ, keep_venv=args.keep_venv, purge=args.purge,
                         remove_venv=args.remove_venv,
                         no_systemctl=args.no_systemctl)
    except (InstallError, ConfigError, AdapterError, OSError) as error:
        print("coinpaper-lite: error: " + str(error), file=sys.stderr)
        return 1


def command_settings(args):
    try:
        from .gui import run_settings
        return run_settings()
    except ImportError as error:
        raise SettingsError(
            "PySide6 with QtWidgets is required for the settings window; "
            "run ./install.sh or use an interpreter that provides PySide6: "
            + str(error)) from None


def build_parser():
    parser = argparse.ArgumentParser(prog="coinpaper-lite", description=__doc__)
    parser.add_argument("--version", action="version", version="coinpaper-lite " + __version__)
    sub = parser.add_subparsers(dest="command", required=True)

    init = sub.add_parser("init", help="create or update a configuration file")
    init.add_argument("--scene", choices=SCENES)
    init.add_argument("--symbol", choices=ASSETS)
    init.add_argument("--period", choices=PERIODS)
    init.add_argument("--city")
    init.add_argument("--width", type=int)
    init.add_argument("--height", type=int)
    init.add_argument("--interval", type=int, metavar="MINUTES")
    init.add_argument("--desktop", choices=DESKTOPS)
    init.add_argument("--language", choices=LANGUAGES)
    init.add_argument("--force", action="store_true")
    init.set_defaults(handler=command_init)

    apply = sub.add_parser("apply", help="refresh the quote, render and set wallpaper")
    apply.add_argument("--offline", action="store_true", help="use only the local cache")
    apply.add_argument("--json", action="store_true")
    apply.set_defaults(handler=command_apply)

    render = sub.add_parser("render", help="render one PNG without changing wallpaper")
    render.add_argument("--output", help="output PNG path")
    render.add_argument("--offline", action="store_true", help="use only the local cache")
    render.add_argument("--json", action="store_true")
    render.set_defaults(handler=command_render)

    restore_cmd = sub.add_parser("restore", help="restore the wallpaper saved before apply")
    restore_cmd.add_argument("--json", action="store_true")
    restore_cmd.set_defaults(handler=command_restore)

    status_cmd = sub.add_parser("status", help="show configuration, backup and last run")
    status_cmd.add_argument("--json", action="store_true")
    status_cmd.set_defaults(handler=command_status)

    stats_cmd = sub.add_parser("stats", help="summarize render and CPU measurements")
    stats_cmd.add_argument("--json", action="store_true")
    stats_cmd.add_argument("--interval", type=int, metavar="MINUTES")
    stats_cmd.set_defaults(handler=command_stats)

    units_cmd = sub.add_parser("units", help="write systemd user service and timer files")
    units_cmd.add_argument("--launcher", help="path recorded in ExecStart")
    units_cmd.add_argument("--json", action="store_true")
    units_cmd.set_defaults(handler=command_units)

    uninstall_cmd = sub.add_parser(
        "uninstall", help="restore the wallpaper and remove the installed application")
    uninstall_cmd.add_argument("--keep-venv", action="store_true",
                               help="keep the installer-managed virtualenv (default)")
    uninstall_cmd.add_argument("--remove-venv", action="store_true",
                               help="ask for confirmation and remove the installer-managed virtualenv")
    uninstall_cmd.add_argument("--purge", action="store_true",
                               help="also remove config, measurements and quote cache "
                                    "(does not remove the virtualenv)")
    uninstall_cmd.add_argument("--no-systemctl", action="store_true",
                               help="skip systemctl calls")
    uninstall_cmd.set_defaults(handler=command_uninstall)

    settings_cmd = sub.add_parser("settings", help="open the settings window")
    settings_cmd.set_defaults(handler=command_settings)
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except (ConfigError, ServiceError, AdapterError, RenderError, SettingsError,
            OSError) as error:
        print("coinpaper-lite: error: " + str(error), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
