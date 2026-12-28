import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import (ROOT, base_env, environ, make_config, make_snapshot,
                     paths_for, run_cli, tempdir, write_cache)

from coinpaper_lite import cli as cli_module
from coinpaper_lite import service
from coinpaper_lite.adapters import _parse_gvariant
from coinpaper_lite.config import save


def gget(env, schema, key):
    return subprocess.run(["gsettings", "get", schema, key], env=env,
                          capture_output=True, text=True, check=True).stdout.strip()


class CliTest(unittest.TestCase):
    def setUp(self):
        self.base = tempdir(self)
        self.env = base_env(self.base)
        self.paths = paths_for(self.env)
        self.schema = "org.gnome.desktop.background"

    def cli(self, *args, env=None):
        return run_cli(list(args), env or self.env)

    def test_init_apply_status_stats_restore(self):
        result = self.cli("init", "--scene", "Landscape", "--symbol", "BTC",
                          "--period", "24H", "--city", "Moscow", "--width", "640",
                          "--height", "360", "--interval", "6")
        self.assertEqual(result.returncode, 0, result.stderr)
        config = json.loads(self.paths.config_file.read_text())
        self.assertEqual(config["scene"], "Landscape")
        self.assertEqual(config["interval_minutes"], 6)
        again = self.cli("init")
        self.assertEqual(again.returncode, 1)
        forced = self.cli("init", "--force", "--scene", "Zen", "--interval", "6")
        self.assertEqual(forced.returncode, 0, forced.stderr)
        self.assertEqual(json.loads(self.paths.config_file.read_text())["scene"], "Zen")
        write_cache(self.paths, make_snapshot(end=1720785600))
        before = {key: gget(self.env, self.schema, key)
                  for key in ("picture-uri", "picture-uri-dark")}
        applied = self.cli("apply", "--offline", "--json")
        self.assertEqual(applied.returncode, 0, applied.stderr)
        record = json.loads(applied.stdout)
        self.assertEqual(record["status"], "ok")
        self.assertEqual(record["desktop"], "gnome")
        self.assertEqual(record["scene"], "Zen")
        self.assertEqual(_parse_gvariant(gget(self.env, self.schema, "picture-uri")),
                         (self.paths.state_dir / "current.png").resolve().as_uri())
        status = self.cli("status", "--json")
        self.assertEqual(status.returncode, 0, status.stderr)
        info = json.loads(status.stdout)
        self.assertTrue(info["config_exists"])
        self.assertEqual(info["backup"]["desktop"], "gnome")
        self.assertEqual(info["last"]["scene"], "Zen")
        self.assertTrue(info["current_exists"])
        stats = self.cli("stats", "--json")
        self.assertEqual(stats.returncode, 0, stats.stderr)
        summary = json.loads(stats.stdout)
        self.assertEqual(summary["cycles_ok"], 1)
        self.assertAlmostEqual(summary["estimated_avg_cpu_pct_of_one_core"],
                               round(record["cpu_s"] / (6 * 60) * 100, 3))
        restored = self.cli("restore", "--json")
        self.assertEqual(restored.returncode, 0, restored.stderr)
        for key in before:
            self.assertEqual(_parse_gvariant(gget(self.env, self.schema, key)),
                             _parse_gvariant(before[key]))
        missing = self.cli("restore")
        self.assertEqual(missing.returncode, 1)
        self.assertIn("no previous wallpaper backup", missing.stderr)

    def test_errors_without_config_or_cache(self):
        no_config = self.cli("apply", "--offline")
        self.assertEqual(no_config.returncode, 1)
        self.assertIn("configuration not found", no_config.stderr)
        bad = self.cli("init", "--width", "10")
        self.assertEqual(bad.returncode, 1)
        self.assertIn("width", bad.stderr)
        self.assertEqual(self.cli("init").returncode, 0)
        no_cache = self.cli("apply", "--offline")
        self.assertEqual(no_cache.returncode, 1)
        self.assertIn("no usable quote snapshot", no_cache.stderr)
        rendered = self.cli("render", "--offline", "--output",
                            str(self.base / "missing.png"))
        self.assertEqual(rendered.returncode, 1)
        self.assertIn("no usable quote snapshot", rendered.stderr)
        self.assertFalse((self.base / "missing.png").exists())

    def test_clock_skew_hint_localized_in_cli(self):
        quotes, _ = service._core_modules()
        with environ(self.env), \
                contextlib.redirect_stdout(io.StringIO()) as out, \
                contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(
                cli_module.main(["init", "--language", "ru"]), 0)
            with patch.object(
                    quotes, "refresh",
                    side_effect=quotes.ClockSkewError(
                        "Check the system date and time")):
                self.assertEqual(
                    cli_module.main(["apply", "--json"]), 1)
            text = out.getvalue()
            record = json.loads(text[text.index("{"):])
            self.assertEqual(record["status"], "error")
            self.assertEqual(
                record["error"], service.CLOCK_SKEW_HINTS["ru"])
            self.assertEqual(err.getvalue(), "")
            out.truncate(0)
            out.seek(0)
            self.assertEqual(
                cli_module.main(["init", "--force", "--language", "en"]), 0)
            with patch.object(
                    quotes, "refresh",
                    side_effect=quotes.ClockSkewError(
                        "Check the system date and time")):
                self.assertEqual(
                    cli_module.main([
                        "render", "--output", str(self.base / "missing.png")]),
                    1)
            self.assertIn(
                "coinpaper-lite: error: " + service.CLOCK_SKEW_HINTS["en"],
                err.getvalue())
            self.assertFalse((self.base / "missing.png").exists())

    def test_init_updates_existing_fields(self):
        self.assertEqual(self.cli("init", "--interval", "8", "--scene", "Zen").returncode, 0)
        result = self.cli("init", "--symbol", "ETH")
        self.assertEqual(result.returncode, 0, result.stderr)
        config = json.loads(self.paths.config_file.read_text())
        self.assertEqual(config["symbol"], "ETH")
        self.assertEqual(config["scene"], "Zen")
        self.assertEqual(config["interval_minutes"], 8)

    def test_init_city_requires_exact_match_and_canonicalizes(self):
        bad = self.cli("init", "--city", "Mosco")
        self.assertEqual(bad.returncode, 1)
        self.assertIn("city not found", bad.stderr)
        self.assertFalse(self.paths.config_file.exists())
        good = self.cli("init", "--city", "москва")
        self.assertEqual(good.returncode, 0, good.stderr)
        config = json.loads(self.paths.config_file.read_text())
        self.assertEqual(config["city"], "Moscow")

    def test_render_command(self):
        self.assertEqual(self.cli("init", "--width", "640", "--height", "360").returncode, 0)
        write_cache(self.paths, make_snapshot(end=1720785600))
        output = self.base / "preview.png"
        result = self.cli("render", "--offline", "--output", str(output), "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        info = json.loads(result.stdout)
        self.assertEqual(info["status"], "ok")
        self.assertEqual(info["render"]["width"], 640)
        self.assertTrue(output.is_file())
        self.assertFalse(self.paths.state_dir.joinpath("backup.json").exists())

    def test_units_command(self):
        self.assertEqual(self.cli("init", "--interval", "7").returncode, 0)
        env = dict(self.env, XDG_CURRENT_DESKTOP="XFCE")
        result = self.cli("units", "--launcher", "/opt/lite/coinpaper-lite",
                          "--json", env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        paths = json.loads(result.stdout)
        service_text = Path(paths["service"]).read_text()
        timer_text = Path(paths["timer"]).read_text()
        self.assertNotIn("Environment=XDG_CURRENT_DESKTOP", service_text)
        self.assertIn("ExecStart=/opt/lite/coinpaper-lite apply", service_text)
        self.assertIn("OnUnitActiveSec=7min", timer_text)
        self.assertEqual(self.cli("init", "--force", "--desktop", "gnome",
                                  "--interval", "11").returncode, 0)
        result = self.cli("units", "--launcher", "/opt/lite/coinpaper-lite", env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.splitlines()
        self.assertEqual(len(lines), 2)
        self.assertNotIn("Environment=", Path(lines[0]).read_text())
        self.assertIn("OnUnitActiveSec=11min", Path(lines[1]).read_text())

    def test_units_command_default_uses_installed_wrapper(self):
        self.assertEqual(self.cli("init", "--interval", "7").returncode, 0)
        wrapper = Path(self.env["XDG_DATA_HOME"]) / "coinpaper-lite" / "coinpaper-lite"
        wrapper.parent.mkdir(parents=True)
        wrapper.write_text(
            "#!/bin/sh\nexec '/opt/venv/bin/python3' -B coinpaper-lite.py \"$@\"\n")
        wrapper.chmod(0o755)
        result = self.cli("units", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        paths = json.loads(result.stdout)
        service_text = Path(paths["service"]).read_text()
        self.assertIn("ExecStart=" + str(wrapper.resolve()) + " apply", service_text)
        self.assertNotIn("coinpaper-lite.py", service_text)


class CliHelpLocalizationTest(unittest.TestCase):
    def setUp(self):
        self.base = tempdir(self)
        self.env = base_env(self.base)
        self.paths = paths_for(self.env)

    def localized_env(self, lang, columns=80):
        env = dict(self.env)
        env.update({
            "LANG": "ru_RU.UTF-8" if lang == "ru" else "en_US.UTF-8",
            "LC_ALL": "",
            "LC_MESSAGES": "",
            "COLUMNS": str(columns),
        })
        return env

    def run_install(self, *args, env=None):
        return subprocess.run(
            [sys.executable, "-B", str(ROOT / "install.py"),
             *map(str, args)],
            env=env or self.env, capture_output=True, text=True,
            timeout=60)

    @staticmethod
    def normalized(text):
        return " ".join(text.split())

    def assert_width(self, result, width):
        lines = result.stdout.splitlines()
        self.assertTrue(
            all(len(line) <= width for line in lines),
            [(len(line), line) for line in lines if len(line) > width])

    def test_all_help_localized_and_fits_80_120(self):
        commands = [
            ("root", []),
            ("install", None),
            ("init", ["init"]),
            ("apply", ["apply"]),
            ("render", ["render"]),
            ("restore", ["restore"]),
            ("status", ["status"]),
            ("stats", ["stats"]),
            ("units", ["units"]),
            ("doctor", ["doctor"]),
            ("uninstall", ["uninstall"]),
            ("settings", ["settings"]),
        ]
        expected = {
            "en": {
                "root": ["usage: coinpaper-lite",
                         "Command line interface for Coinpaper Lite.",
                         "positional arguments:", "options:",
                         "show this help message and exit",
                         "diagnose the environment, configuration and installation"],
                "doctor": ["usage: coinpaper-lite doctor",
                           "print the diagnostic report as JSON",
                           "check an interpreter that already has PySide6",
                           "check a user virtualenv with PySide6",
                           "check a virtualenv at PATH with PySide6"],
                "install": ["usage: install.py",
                            "Diagnostics",
                            "Python interpreter and virtualenv",
                            "Installation", "Updates and maintenance",
                            "Removal",
                            "run read-only environment diagnostics and exit",
                            "print the diagnostic report as JSON (with --check)"],
            },
            "ru": {
                "root": ["Использование: coinpaper-lite",
                         "Интерфейс командной строки Coinpaper Lite.",
                         "позиционные аргументы:", "параметры:",
                         "показать эту справку и выйти",
                         "проверить окружение, конфигурацию и установку"],
                "doctor": ["Использование: coinpaper-lite doctor",
                           "вывести диагностический отчёт в формате JSON",
                           "проверить интерпретатор с уже установленным PySide6",
                           "проверить пользовательское виртуальное окружение с PySide6",
                           "проверить виртуальное окружение в PATH с PySide6"],
                "install": ["Использование: install.py",
                            "Диагностика",
                            "Выбор Python и виртуального окружения",
                            "Установка", "Обновление и обслуживание",
                            "Удаление",
                            "выполнить диагностику окружения без изменения системы и выйти",
                            "вывести диагностический отчёт в JSON (вместе с --check)"],
            },
        }
        for lang in ("en", "ru"):
            for columns in (80, 120):
                for name, args in commands:
                    with self.subTest(lang=lang, columns=columns,
                                      command=name):
                        env = self.localized_env(lang, columns)
                        if name == "install":
                            result = self.run_install("--help", env=env)
                        else:
                            result = run_cli([*args, "--help"], env)
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assert_width(result, columns)
                        normalized = self.normalized(result.stdout)
                        for snippet in expected[lang].get(name, []):
                            self.assertIn(snippet, normalized)
                        if name == "install":
                            for option in (
                                    "--check", "--json", "--python PATH",
                                    "--setup-venv", "--venv-dir PATH",
                                    "--auto-config", "--enable", "--apply",
                                    "--force", "--units-only",
                                    "--no-systemctl", "--uninstall",
                                    "--keep-venv", "--remove-venv",
                                    "--purge"):
                                self.assertIn(option, normalized)
        shell_help = subprocess.run(
            [str(ROOT / "install.sh"), "--help"],
            env=self.localized_env("ru", 80), capture_output=True,
            text=True, timeout=60)
        self.assertEqual(shell_help.returncode, 0, shell_help.stderr)
        self.assertIn("Использование: install.py", shell_help.stdout)
        self.assertIn("Диагностика", shell_help.stdout)

    def test_argparse_errors_localized_and_doctor_usage(self):
        before = sorted(str(path.relative_to(self.base))
                        for path in self.base.rglob("*"))
        cases = {
            "en": [
                (["doctor", "--bogus"], "usage: coinpaper-lite doctor",
                 "coinpaper-lite doctor: error:",
                 "unrecognized arguments: --bogus"),
                (["doctor", "--python"], "usage: coinpaper-lite doctor",
                 "coinpaper-lite doctor: error:",
                 "argument --python: expected one argument"),
                ([], "usage: coinpaper-lite",
                 "coinpaper-lite: error:",
                 "the following arguments are required: command"),
                (["bogus"], "usage: coinpaper-lite",
                 "coinpaper-lite: error:",
                 "argument command: invalid choice: 'bogus'"),
                (["init", "--width", "abc"], "usage: coinpaper-lite init",
                 "coinpaper-lite init: error:",
                 "argument --width: invalid int value: 'abc'"),
                (["init", "--scene", "Bad"], "usage: coinpaper-lite init",
                 "coinpaper-lite init: error:",
                 "argument --scene: invalid choice: 'Bad'"),
            ],
            "ru": [
                (["doctor", "--bogus"],
                 "Использование: coinpaper-lite doctor",
                 "coinpaper-lite doctor: ошибка:",
                 "нераспознанные аргументы: --bogus"),
                (["doctor", "--python"],
                 "Использование: coinpaper-lite doctor",
                 "coinpaper-lite doctor: ошибка:",
                 "аргумент --python: ожидается одно значение"),
                ([], "Использование: coinpaper-lite",
                 "coinpaper-lite: ошибка:",
                 "требуются следующие аргументы: команда"),
                (["bogus"], "Использование: coinpaper-lite",
                 "coinpaper-lite: ошибка:",
                 "аргумент команда: недопустимое значение 'bogus'"),
                (["init", "--width", "abc"],
                 "Использование: coinpaper-lite init",
                 "coinpaper-lite init: ошибка:",
                 "аргумент --width: недопустимое значение типа int: 'abc'"),
                (["init", "--scene", "Bad"],
                 "Использование: coinpaper-lite init",
                 "coinpaper-lite init: ошибка:",
                 "аргумент --scene: недопустимое значение 'Bad'"),
            ],
        }
        for lang, lang_cases in cases.items():
            env = self.localized_env(lang, 80)
            for args, usage_line, error_prefix, message in lang_cases:
                with self.subTest(lang=lang, args=args):
                    result = run_cli(args, env)
                    self.assertEqual(result.returncode, 2)
                    self.assertEqual(result.stdout, "")
                    lines = result.stderr.splitlines()
                    self.assertTrue(
                        lines[0].startswith(usage_line), lines)
                    self.assertIn(error_prefix, lines[-1])
                    self.assertIn(message, lines[-1])
                    if args[:1] == ["doctor"]:
                        self.assertNotIn(
                            "{init,apply,render", result.stderr)

            install_json = self.run_install("--json", env=env)
            self.assertEqual(install_json.returncode, 2)
            self.assertEqual(install_json.stdout, "")
            if lang == "en":
                self.assertTrue(install_json.stderr.startswith(
                    "usage: install.py"))
                self.assertIn(
                    "install.py: error: --json requires --check",
                    install_json.stderr)
            else:
                self.assertTrue(install_json.stderr.startswith(
                    "Использование: install.py"))
                self.assertIn(
                    "install.py: ошибка: параметр --json "
                    "используется только вместе с --check",
                    install_json.stderr)
        after = sorted(str(path.relative_to(self.base))
                       for path in self.base.rglob("*"))
        self.assertEqual(after, before)

    def test_json_option_help_present_for_all_commands(self):
        for command in ("apply", "render", "restore", "status", "stats",
                        "units", "doctor"):
            with self.subTest(command=command):
                result = run_cli(
                    [command, "--help"],
                    self.localized_env("en", 80))
                self.assertEqual(result.returncode, 0, result.stderr)
                lines = result.stdout.splitlines()
                json_lines = [
                    line.strip() for line in lines
                    if line.strip().startswith("--json")
                ]
                self.assertTrue(json_lines, lines)
                self.assertTrue(
                    any(len(line.split()) > 1 for line in json_lines),
                    json_lines)
                self.assertIn("JSON", " ".join(json_lines))

    def test_ignored_explicit_argument_localized(self):
        before = sorted(str(path.relative_to(self.base))
                        for path in self.base.rglob("*"))
        for lang in ("en", "ru"):
            env = self.localized_env(lang, 80)
            for flag in ("--json=yes", "--setup-venv=yes"):
                with self.subTest(lang=lang, command="doctor",
                                  flag=flag):
                    result = run_cli(["doctor", flag], env)
                    self.assertEqual(result.returncode, 2)
                    self.assertEqual(result.stdout, "")
                    lines = result.stderr.splitlines()
                    option = flag.split("=", 1)[0]
                    if lang == "en":
                        self.assertTrue(lines[0].startswith(
                            "usage: coinpaper-lite doctor"))
                        self.assertEqual(
                            lines[-1],
                            f"coinpaper-lite doctor: error: argument "
                            f"{option}: ignored explicit argument 'yes'")
                    else:
                        self.assertTrue(lines[0].startswith(
                            "Использование: coinpaper-lite doctor"))
                        self.assertIn(
                            f"coinpaper-lite doctor: ошибка: аргумент "
                            f"{option}: лишний явный аргумент 'yes'",
                            lines[-1])
                        self.assertNotIn(
                            "ignored explicit argument", result.stderr)
            with self.subTest(lang=lang, command="apply",
                              flag="--offline=yes"):
                result = run_cli(["apply", "--offline=yes"], env)
                self.assertEqual(result.returncode, 2)
                if lang == "en":
                    self.assertIn(
                        "coinpaper-lite apply: error: argument --offline: "
                        "ignored explicit argument 'yes'",
                        result.stderr)
                else:
                    self.assertIn(
                        "coinpaper-lite apply: ошибка: аргумент --offline: "
                        "лишний явный аргумент 'yes'",
                        result.stderr)
                    self.assertNotIn(
                        "ignored explicit argument", result.stderr)
            with self.subTest(lang=lang, command="install.sh --check"):
                result = subprocess.run(
                    [str(ROOT / "install.sh"), "--check", "--json=yes"],
                    env=env, capture_output=True, text=True, timeout=60)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                lines = result.stderr.splitlines()
                if lang == "en":
                    self.assertTrue(lines[0].startswith(
                        "usage: install.py"))
                    self.assertEqual(
                        lines[-1],
                        "install.py: error: argument --json: "
                        "ignored explicit argument 'yes'")
                else:
                    self.assertTrue(lines[0].startswith(
                        "Использование: install.py"))
                    self.assertEqual(
                        lines[-1],
                        "install.py: ошибка: аргумент --json: лишний явный "
                        "аргумент 'yes'")
                    self.assertNotIn(
                        "ignored explicit argument", result.stderr)
        after = sorted(str(path.relative_to(self.base))
                       for path in self.base.rglob("*"))
        self.assertEqual(after, before)

    def test_help_and_error_language_follow_config_over_locale(self):
        save(self.paths, make_config(language="ru"))
        env_en = self.localized_env("en", 80)
        help_ru = run_cli(["doctor", "--help"], env_en)
        self.assertTrue(help_ru.stdout.startswith(
            "Использование: coinpaper-lite doctor"))
        error_ru = run_cli(["doctor", "--bogus"], env_en)
        self.assertIn("ошибка: нераспознанные аргументы", error_ru.stderr)
        install_ru = self.run_install("--help", env=env_en)
        self.assertIn("Использование: install.py", install_ru.stdout)
        self.assertIn("Диагностика", install_ru.stdout)

        save(self.paths, make_config(language="en"))
        env_ru = self.localized_env("ru", 80)
        help_en = run_cli(["doctor", "--help"], env_ru)
        self.assertTrue(help_en.stdout.startswith(
            "usage: coinpaper-lite doctor"))
        error_en = run_cli(["doctor", "--bogus"], env_ru)
        self.assertIn("error: unrecognized arguments", error_en.stderr)
        install_en = self.run_install("--help", env=env_ru)
        self.assertIn("usage: install.py", install_en.stdout)
        self.assertIn("Diagnostics", install_en.stdout)

    def test_existing_commands_and_arguments_remain_parseable(self):
        parser = cli_module.build_parser("en")
        parsed = parser.parse_args([
            "init", "--scene", "Zen", "--symbol", "ETH",
            "--period", "7D", "--city", "Moscow", "--width", "640",
            "--height", "360", "--interval", "6",
            "--desktop", "gnome", "--language", "ru", "--force"])
        self.assertEqual(parsed.command, "init")
        self.assertEqual(parsed.scene, "Zen")
        self.assertEqual(parsed.width, 640)
        self.assertTrue(parsed.force)
        for args, command in (
                (["apply", "--offline", "--json"], "apply"),
                (["render", "--output", "x.png", "--offline", "--json"],
                 "render"),
                (["restore", "--json"], "restore"),
                (["status", "--json"], "status"),
                (["stats", "--interval", "10", "--json"], "stats"),
                (["units", "--launcher", "/opt/lite", "--json"], "units"),
                (["doctor", "--json", "--python", "/usr/bin/python3"],
                 "doctor"),
                (["doctor", "--setup-venv", "--venv-dir", "/tmp/venv"],
                 "doctor"),
                (["uninstall", "--keep-venv", "--purge",
                  "--no-systemctl"], "uninstall"),
                (["settings"], "settings")):
            with self.subTest(command=command, args=args):
                namespace = parser.parse_args(args)
                self.assertEqual(namespace.command, command)


if __name__ == "__main__":
    unittest.main()
