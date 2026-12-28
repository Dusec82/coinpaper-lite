"""Command line interface for Coinpaper Lite."""
import argparse
import json
import os
from pathlib import Path
import sys

from . import __version__
from .adapters import AdapterError, BackupError as AdapterBackupError
from .config import (ASSETS, DEFAULTS, DESKTOPS, LANGUAGES, PERIODS, SCENES,
                     ConfigError, Paths, encode, load, save)
from .render import RenderError
from .service import (BackupError as ServiceBackupError, NoBackupError,
                      OperationBusy, ServiceError, apply_cycle, backup_path,
                      render_preview, restore, stats_summary, status)


def _paths(env=None):
    return Paths.from_env(env)


def _print_json(value):
    print(json.dumps(value, indent=2, ensure_ascii=False, sort_keys=True))


def command_init(args):
    from .settings import normalize_settings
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
    from . import i18n, installer
    import shlex
    env = os.environ
    lang = i18n.resolve_cli_language(env)
    paths = _paths(env)
    backup_file = backup_path(paths)
    try:
        record = restore(paths, env=env)
    except (ServiceError, AdapterError) as error:
        backup_corrupt = isinstance(
            error, (ServiceBackupError, AdapterBackupError))
        details = [
            i18n.tr(
                lang, "install.error.detail.error",
                error=str(error)),
            i18n.tr(
                lang, "restore.error.detail.backup",
                path=shlex.quote(str(backup_file))),
        ]
        if isinstance(error, OperationBusy):
            cause_key = "uninstall.error.cause.lock_busy"
            cause_params = {}
            consequence_key = (
                "restore.error.consequence.no_backup")
            action_key = "restore.error.action.wait_lock"
            command = i18n.tr(
                lang, "restore.error.command.retry")
        elif isinstance(error, NoBackupError):
            cause_key = "restore.error.cause.no_backup"
            cause_params = {}
            consequence_key = (
                "restore.error.consequence.no_backup")
            action_key = "restore.error.action.no_backup"
            command = None
        elif backup_corrupt:
            cause_key = "restore.error.cause.backup_corrupt"
            cause_params = {
                "path": shlex.quote(str(backup_file)),
            }
            consequence_key = (
                "restore.error.consequence.kept")
            action_key = "restore.error.action.fix_backup"
            command = i18n.tr(
                lang, "restore.error.command.retry")
        else:
            cause_key = "restore.error.cause.desktop"
            cause_params = {}
            consequence_key = (
                "restore.error.consequence.kept")
            action_key = "restore.error.action.fix_desktop"
            command = i18n.tr(
                lang, "restore.error.command.retry")
        raise installer._failure(
            env, lang,
            cause_key=cause_key, cause_params=cause_params,
            consequence_key=consequence_key,
            details=details, action_key=action_key,
            command=command) from error
    if args.json:
        _print_json(record)
    else:
        print(i18n.tr(
            lang, "restore.progress.success",
            desktop=installer._desktop_display(record["desktop"]),
            backup=shlex.quote(str(backup_file))))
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
    from .settings import launcher_path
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


def command_doctor(args):
    from . import diagnostics, i18n
    env = os.environ
    paths = _paths(env)
    config = None
    try:
        config = load(paths)
    except (ConfigError, OSError):
        config = None
    report = diagnostics.run_checks(
        env, paths, python=args.python,
        setup_venv_requested=args.setup_venv,
        venv_dir=args.venv_dir, config=config, installed=True)
    if args.json:
        print(report.to_json())
    else:
        lang = i18n.resolve_language(config, env)
        diagnostics.render_report(
            report, lang=lang, output=print, context="doctor")
    return report.exit_code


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
    from .settings import SettingsError
    try:
        from .gui import run_settings
        return run_settings()
    except ImportError as error:
        raise SettingsError(
            "PySide6 with QtWidgets is required for the settings window; "
            "run ./install.sh or use an interpreter that provides PySide6: "
            + str(error)) from None


def build_parser(lang=None):
    from . import i18n
    lang = lang or i18n.resolve_cli_language()
    text = lambda key: i18n.tr(lang, key)
    parser = i18n.LocalizedArgumentParser(
        prog="coinpaper-lite",
        description=text("cli.description"),
        lang=lang)
    parser.add_argument(
        "--version", action="version",
        version="coinpaper-lite " + __version__,
        help=text("cli.option.version"))
    sub = parser.add_subparsers(
        dest="command", required=True,
        metavar=text("cli.argparse.command_metavar"))

    init = sub.add_parser(
        "init", help=text("cli.command.init.help"),
        description=text("cli.command.init.help"))
    init.add_argument(
        "--scene", choices=SCENES, metavar="SCENE",
        help=text("cli.init.scene"))
    init.add_argument(
        "--symbol", choices=ASSETS, metavar="SYMBOL",
        help=text("cli.init.symbol"))
    init.add_argument(
        "--period", choices=PERIODS, metavar="PERIOD",
        help=text("cli.init.period"))
    init.add_argument("--city", help=text("cli.init.city"))
    init.add_argument(
        "--width", type=int, help=text("cli.init.width"))
    init.add_argument(
        "--height", type=int, help=text("cli.init.height"))
    init.add_argument(
        "--interval", type=int, metavar="MINUTES",
        help=text("cli.init.interval"))
    init.add_argument(
        "--desktop", choices=DESKTOPS, metavar="DESKTOP",
        help=text("cli.init.desktop"))
    init.add_argument(
        "--language", choices=LANGUAGES, metavar="LANGUAGE",
        help=text("cli.init.language"))
    init.add_argument(
        "--force", action="store_true",
        help=text("cli.init.force"))
    init.set_defaults(handler=command_init)

    apply = sub.add_parser(
        "apply", help=text("cli.command.apply.help"),
        description=text("cli.command.apply.help"))
    apply.add_argument(
        "--offline", action="store_true",
        help=text("cli.option.offline"))
    apply.add_argument(
        "--json", action="store_true",
        help=text("cli.option.json"))
    apply.set_defaults(handler=command_apply)

    render = sub.add_parser(
        "render", help=text("cli.command.render.help"),
        description=text("cli.command.render.help"))
    render.add_argument("--output", help=text("cli.option.output"))
    render.add_argument(
        "--offline", action="store_true",
        help=text("cli.option.offline"))
    render.add_argument(
        "--json", action="store_true",
        help=text("cli.option.json"))
    render.set_defaults(handler=command_render)

    restore_cmd = sub.add_parser(
        "restore", help=text("cli.command.restore.help"),
        description=text("cli.command.restore.help"))
    restore_cmd.add_argument(
        "--json", action="store_true",
        help=text("cli.option.json"))
    restore_cmd.set_defaults(handler=command_restore)

    status_cmd = sub.add_parser(
        "status", help=text("cli.command.status.help"),
        description=text("cli.command.status.help"))
    status_cmd.add_argument(
        "--json", action="store_true",
        help=text("cli.option.json"))
    status_cmd.set_defaults(handler=command_status)

    stats_cmd = sub.add_parser(
        "stats", help=text("cli.command.stats.help"),
        description=text("cli.command.stats.help"))
    stats_cmd.add_argument(
        "--json", action="store_true",
        help=text("cli.option.json"))
    stats_cmd.add_argument(
        "--interval", type=int, metavar="MINUTES",
        help=text("cli.option.interval"))
    stats_cmd.set_defaults(handler=command_stats)

    units_cmd = sub.add_parser(
        "units", help=text("cli.command.units.help"),
        description=text("cli.command.units.help"))
    units_cmd.add_argument(
        "--launcher", help=text("cli.option.launcher"))
    units_cmd.add_argument(
        "--json", action="store_true",
        help=text("cli.option.json"))
    units_cmd.set_defaults(handler=command_units)

    doctor_cmd = sub.add_parser(
        "doctor", help=text("cli.command.doctor.help"),
        description=text("cli.command.doctor.help"))
    doctor_cmd.add_argument(
        "--json", action="store_true",
        help=text("cli.doctor.json"))
    doctor_cmd.add_argument(
        "--python", metavar="PATH",
        help=text("cli.doctor.python"))
    doctor_cmd.add_argument(
        "--setup-venv", action="store_true",
        help=text("cli.doctor.setup_venv"))
    doctor_cmd.add_argument(
        "--venv-dir", metavar="PATH",
        help=text("cli.doctor.venv_dir"))
    doctor_cmd.set_defaults(handler=command_doctor)

    uninstall_cmd = sub.add_parser(
        "uninstall", help=text("cli.command.uninstall.help"),
        description=text("cli.command.uninstall.help"))
    uninstall_cmd.add_argument(
        "--keep-venv", action="store_true",
        help=text("cli.option.keep_venv"))
    uninstall_cmd.add_argument(
        "--remove-venv", action="store_true",
        help=text("cli.option.remove_venv"))
    uninstall_cmd.add_argument(
        "--purge", action="store_true",
        help=text("cli.option.purge"))
    uninstall_cmd.add_argument(
        "--no-systemctl", action="store_true",
        help=text("cli.option.no_systemctl"))
    uninstall_cmd.set_defaults(handler=command_uninstall)

    settings_cmd = sub.add_parser(
        "settings", help=text("cli.command.settings.help"),
        description=text("cli.command.settings.help"))
    settings_cmd.set_defaults(handler=command_settings)
    return parser


def main(argv=None):
    from . import i18n
    env = os.environ
    lang = i18n.resolve_cli_language(env)
    parser = build_parser(lang)
    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except (ConfigError, ServiceError, AdapterError, RenderError,
            OSError) as error:
        lines = getattr(error, "lines", None)
        if lines:
            print("coinpaper-lite: error: " + lines[0],
                  file=sys.stderr)
            for line in lines[1:]:
                print(line, file=sys.stderr)
        else:
            print("coinpaper-lite: error: " + str(error),
                  file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    except Exception as error:
        if (type(error).__name__ == "SettingsError"
                and type(error).__module__ == "coinpaper_lite.settings"):
            print("coinpaper-lite: error: " + str(error), file=sys.stderr)
            return 1
        raise


if __name__ == "__main__":
    sys.exit(main())
