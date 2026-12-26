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
from support import (base_env, environ, make_snapshot, paths_for, run_cli,
                     tempdir, write_cache)

from coinpaper_lite import cli as cli_module
from coinpaper_lite import service
from coinpaper_lite.adapters import _parse_gvariant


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


if __name__ == "__main__":
    unittest.main()
