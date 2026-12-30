import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from coinpaper_lite import diagnostics
from coinpaper_lite import i18n
from coinpaper_lite.config import DEFAULTS


FULL_FLAGS = {
    "pni", "ssse3", "sse4_1", "sse4_2", "popcnt", "cx16", "lahf_lm",
}


def run_linux_cpu(machine="x86_64", flags=FULL_FLAGS, **kwargs):
    return diagnostics.run_checks(
        None, None, system="Linux", machine=machine, cpu_flags=flags, **kwargs)


def by_id(report, check_id):
    return next(result for result in report.results if result.id == check_id)


def disk_group_for(report, target):
    for result in report.results:
        if result.group != "disk":
            continue
        targets = result.data.get("targets", [])
        if target in targets or result.data.get("target") == target:
            return result
    raise AssertionError(f"no disk group for target {target!r}")


def python_env(version=(3, 14, 10), *, ok=True, sqlite3=True, ssl=True,
               zoneinfo=True, venv=True, ensurepip=True, pip=True,
               error=None, implementation="cpython", abiflags="",
               gil_disabled=False, platform_system="Linux",
               platform_machine="x86_64", sys_platform="linux",
               sysconfig_platform="linux-x86_64",
               libc_name="glibc", libc_version="2.39",
               **overrides):
    if not ok:
        data = {
            "ok": False,
            "executable": "/usr/bin/python3",
            "version": None,
            "version_string": None,
            "sqlite3": False,
            "ssl": False,
            "zoneinfo": False,
            "venv": False,
            "ensurepip": False,
            "pip": False,
            "error": error or "probe failed",
        }
    else:
        version_list = [int(part) for part in version]
        data = {
            "ok": True,
            "executable": "/usr/bin/python3",
            "version": version_list,
            "version_string": ".".join(str(part) for part in version_list),
            "sqlite3": sqlite3,
            "ssl": ssl,
            "zoneinfo": zoneinfo,
            "venv": venv,
            "ensurepip": ensurepip,
            "pip": pip,
            "implementation": implementation,
            "abiflags": abiflags,
            "gil_disabled": gil_disabled,
            "platform_system": platform_system,
            "platform_machine": platform_machine,
            "sys_platform": sys_platform,
            "sysconfig_platform": sysconfig_platform,
            "libc_name": libc_name,
            "libc_version": libc_version,
            "error": None,
        }
    data.update(overrides)
    return data


class ResultModelTest(unittest.TestCase):
    def test_status_constants(self):
        self.assertEqual(
            diagnostics.STATUSES,
            ("ok", "warn", "fail", "skip", "unverified"))
        self.assertEqual(diagnostics.STATUS_OK, "ok")
        self.assertEqual(diagnostics.STATUS_WARN, "warn")
        self.assertEqual(diagnostics.STATUS_FAIL, "fail")
        self.assertEqual(diagnostics.STATUS_SKIP, "skip")
        self.assertEqual(diagnostics.STATUS_UNVERIFIED, "unverified")

    def test_check_result_as_dict_is_stable_and_complete(self):
        result = diagnostics.CheckResult(
            id="cpu.example",
            group="cpu",
            severity="required",
            status="fail",
            message_key="diag.cpu.x86_64.missing",
            recommendation_key="diag.cpu.x86_64.recommendation",
            params={"arch": "x86_64", "missing": "POPCNT"},
            data={"missing_features": ["POPCNT"]},
        )
        data = result.as_dict()
        self.assertEqual(data, result.to_dict())
        self.assertEqual(
            set(data),
            {"id", "group", "severity", "status", "message_key",
             "recommendation_key", "params", "data"})
        self.assertEqual(data["status"], "fail")
        self.assertEqual(data["recommendation_key"],
                         "diag.cpu.x86_64.recommendation")
        self.assertEqual(data["params"], {
            "arch": "x86_64", "missing": "POPCNT"})
        self.assertEqual(data["data"], {"missing_features": ["POPCNT"]})
        self.assertEqual(
            json.loads(json.dumps(data, sort_keys=True)), data)

    def test_report_counts_exit_code_and_json(self):
        statuses = ("ok", "warn", "fail", "skip", "unverified")
        severities = ("required", "warning", "required", "info", "info")
        results = [
            diagnostics.CheckResult(
                id=f"check.{status}",
                group="test",
                severity=severity,
                status=status,
                message_key="diag.title",
                params={"value": status},
                data={"value": status},
            )
            for status, severity in zip(statuses, severities)
        ]
        report = diagnostics.DiagnosticReport(results)
        self.assertEqual(report.checks, results)
        self.assertEqual(report.counts(), {status: 1 for status in statuses})
        self.assertEqual(report.exit_code, 1)
        self.assertFalse(report.ok)
        data = report.as_json()
        self.assertEqual(data["exit_code"], 1)
        self.assertFalse(data["ok"])
        self.assertEqual(data["counts"], {status: 1 for status in statuses})
        self.assertEqual(data["checks"], [r.as_dict() for r in results])
        self.assertEqual(data, report.to_dict())
        self.assertEqual(
            json.loads(report.to_json()), report.as_json())

        clean = diagnostics.DiagnosticReport(results[:1])
        self.assertEqual(clean.exit_code, 0)
        self.assertTrue(clean.ok)
        self.assertEqual(clean.counts()["fail"], 0)

    def test_json_does_not_depend_on_render_language(self):
        report = run_linux_cpu(flags=FULL_FLAGS - {"popcnt"})
        before = report.to_json()
        data_before = json.loads(before)
        for lang in ("en", "ru"):
            diagnostics.render_report(
                report, lang=lang, output=lambda line: None)
        self.assertEqual(report.to_json(), before)
        self.assertEqual(json.loads(report.to_json()), data_before)
        self.assertNotIn("Проверка окружения", before)
        self.assertNotIn("Coinpaper Lite environment check", before)
        self.assertEqual(data_before["checks"][1]["status"], "fail")
        self.assertEqual(
            data_before["checks"][1]["message_key"],
            "diag.cpu.x86_64.missing")


class CpuFlagsTest(unittest.TestCase):
    def setUp(self):
        patcher = patch.object(
            diagnostics, "_desktop_results", return_value=[])
        self.addCleanup(patcher.stop)
        patcher.start()
        environment_patcher = patch.object(
            diagnostics, "_environment_results", return_value=[])
        self.addCleanup(environment_patcher.stop)
        environment_patcher.start()
        qt_patcher = patch.object(
            diagnostics, "_qt_result", return_value=None)
        self.addCleanup(qt_patcher.stop)
        qt_patcher.start()

    def test_read_cpu_flags_parses_multiple_processors(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cpuinfo"
            path.write_text(
                "processor\t: 0\n"
                "flags\t\t: fpu PNI ssse3 sse4_1 sse4_2\n"
                "\n"
                "processor\t: 1\n"
                "flags\t\t: popcnt CX16 lahf_lm\n",
                encoding="utf-8")
            flags = diagnostics.read_cpu_flags(path)
            self.assertEqual(
                flags,
                [
                    {"fpu", "pni", "ssse3", "sse4_1", "sse4_2"},
                    {"popcnt", "cx16", "lahf_lm"},
                ])

    def test_read_cpu_flags_supports_features_field(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cpuinfo"
            path.write_text("Features : sse4_1 SSE4_2\n", encoding="utf-8")
            self.assertEqual(
                diagnostics.read_cpu_flags(path), [{"sse4_1", "sse4_2"}])

    def test_read_cpu_flags_normalizes_aliases_per_processor(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cpuinfo"
            path.write_text(
                "processor\t: 0\n"
                "flags\t\t: SSE3 SSSE3 SSE4_1 SSE4_2 POPCNT CMPXCHG16B "
                "LAHF_SAHF\n"
                "\n"
                "processor\t: 1\n"
                "flags\t\t: pni ssse3 sse4_1 sse4_2 popcnt cx16 lahf_lm\n",
                encoding="utf-8")
            canonical = {
                "pni", "ssse3", "sse4_1", "sse4_2", "popcnt", "cx16",
                "lahf_lm",
            }
            self.assertEqual(
                diagnostics.read_cpu_flags(path), [canonical, canonical])
            report = diagnostics.run_checks(
                None, None, system="Linux", machine="x86_64",
                cpuinfo_path=path)
            self.assertEqual(
                by_id(report, "cpu.x86_64_v2").status, "ok")

    def test_read_cpu_flags_marks_missing_flags_block_incomplete(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cpuinfo"
            path.write_text(
                "processor\t: 0\n"
                "flags\t\t: " + " ".join(sorted(FULL_FLAGS)) + "\n"
                "\n"
                "processor\t: 1\n"
                "model name\t: Test CPU\n",
                encoding="utf-8")
            flags = diagnostics.read_cpu_flags(path)
            self.assertEqual(flags, [FULL_FLAGS, None])
            report = diagnostics.run_checks(
                None, None, system="Linux", machine="x86_64",
                cpuinfo_path=path)
            cpu_result = by_id(report, "cpu.x86_64_v2")
            self.assertEqual(cpu_result.status, "warn")
            self.assertEqual(cpu_result.message_key, "diag.cpu.flags_unknown")
            self.assertEqual(cpu_result.data["processor_count"], 2)
            self.assertEqual(cpu_result.data["incomplete_processors"], [1])
            self.assertEqual(report.exit_code, 0)

    def test_empty_flags_field_is_incomplete_not_ok(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cpuinfo"
            path.write_text(
                "processor\t: 0\n"
                "flags\t\t: " + " ".join(sorted(FULL_FLAGS)) + "\n"
                "\n"
                "processor\t: 1\n"
                "flags\t\t:\n",
                encoding="utf-8")
            self.assertEqual(
                diagnostics.read_cpu_flags(path), [FULL_FLAGS, None])
            report = diagnostics.run_checks(
                None, None, system="Linux", machine="x86_64",
                cpuinfo_path=path)
            cpu_result = by_id(report, "cpu.x86_64_v2")
            self.assertEqual(cpu_result.status, "warn")
            self.assertEqual(cpu_result.data["incomplete_processors"], [1])

    def test_read_cpu_flags_missing_or_empty_returns_none(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.assertIsNone(
                diagnostics.read_cpu_flags(root / "missing"))
            empty = root / "empty"
            empty.write_text("processor\t: 0\nmodel name\t: CPU\n",
                             encoding="utf-8")
            self.assertIsNone(diagnostics.read_cpu_flags(empty))


class OsAndCpuChecksTest(unittest.TestCase):
    def setUp(self):
        patcher = patch.object(
            diagnostics, "_desktop_results", return_value=[])
        self.addCleanup(patcher.stop)
        patcher.start()
        environment_patcher = patch.object(
            diagnostics, "_environment_results", return_value=[])
        self.addCleanup(environment_patcher.stop)
        environment_patcher.start()
        qt_patcher = patch.object(
            diagnostics, "_qt_result", return_value=None)
        self.addCleanup(qt_patcher.stop)
        qt_patcher.start()

    def test_linux_and_full_x86_64_v2_pass(self):
        report = run_linux_cpu()
        self.assertEqual(report.exit_code, 0)
        self.assertTrue(report.ok)
        self.assertEqual(
            [result.id for result in report.results],
            ["os", "cpu.x86_64_v2", "python.version", "python.sqlite3",
             "python.ssl", "python.zoneinfo", "python.venv", "pyside6",
             "disk.app+config+state+cache",
             "permissions.app", "permissions.config",
             "permissions.state", "permissions.cache"])
        os_result = by_id(report, "os")
        self.assertEqual(os_result.status, "ok")
        self.assertEqual(os_result.severity, "required")
        self.assertEqual(os_result.message_key, "diag.os.linux")
        self.assertIsNone(os_result.recommendation_key)
        self.assertEqual(os_result.data, {"system": "Linux"})
        cpu_result = by_id(report, "cpu.x86_64_v2")
        self.assertEqual(cpu_result.status, "ok")
        self.assertEqual(cpu_result.severity, "required")
        self.assertEqual(cpu_result.message_key, "diag.cpu.x86_64.ok")
        self.assertIsNone(cpu_result.recommendation_key)
        self.assertEqual(cpu_result.params, {"arch": "x86_64"})
        self.assertEqual(
            cpu_result.data["required_features"],
            list(diagnostics.X86_64_V2_FEATURE_NAMES))
        self.assertEqual(cpu_result.data["architecture"], "x86_64")

    def test_sse3_alias_and_mixed_case_flags_accepted(self):
        flags = {flag.upper() for flag in FULL_FLAGS - {"pni"}}
        flags.add("sse3")
        report = run_linux_cpu(flags=flags)
        cpu_result = by_id(report, "cpu.x86_64_v2")
        self.assertEqual(cpu_result.status, "ok")
        self.assertEqual(report.exit_code, 0)

    def test_non_linux_os_fails(self):
        report = diagnostics.run_checks(
            None, None, system="Windows", machine="x86_64",
            cpu_flags=FULL_FLAGS)
        os_result = by_id(report, "os")
        self.assertEqual(os_result.status, "fail")
        self.assertEqual(os_result.severity, "required")
        self.assertEqual(os_result.message_key, "diag.os.unsupported")
        self.assertEqual(
            os_result.recommendation_key, "diag.os.recommendation")
        self.assertEqual(os_result.params, {"platform": "Windows"})
        self.assertEqual(os_result.data, {"system": "Windows"})
        self.assertEqual(by_id(report, "cpu.x86_64_v2").status, "ok")
        self.assertEqual(report.exit_code, 1)
        self.assertFalse(report.ok)

    def test_linux_os_check_is_case_insensitive(self):
        report = diagnostics.run_checks(
            None, None, system="linux", machine="x86_64",
            cpu_flags=FULL_FLAGS)
        self.assertEqual(by_id(report, "os").status, "ok")

    def test_missing_each_x86_64_v2_feature_fails(self):
        for label, aliases in diagnostics.X86_64_V2_FEATURES:
            with self.subTest(feature=label):
                flags = FULL_FLAGS - set(aliases)
                report = run_linux_cpu(flags=flags)
                cpu_result = by_id(report, "cpu.x86_64_v2")
                self.assertEqual(cpu_result.status, "fail")
                self.assertEqual(cpu_result.severity, "required")
                self.assertEqual(
                    cpu_result.message_key, "diag.cpu.x86_64.missing")
                self.assertEqual(
                    cpu_result.recommendation_key,
                    "diag.cpu.x86_64.recommendation")
                self.assertIn(label, cpu_result.params["missing"])
                self.assertEqual(
                    cpu_result.data["missing_features"], [label])
                self.assertEqual(report.exit_code, 1)

    def test_all_missing_features_are_reported_in_stable_order(self):
        report = run_linux_cpu(flags={"fpu", "cmov"})
        cpu_result = by_id(report, "cpu.x86_64_v2")
        self.assertEqual(cpu_result.status, "fail")
        self.assertEqual(
            cpu_result.data["missing_features"],
            list(diagnostics.X86_64_V2_FEATURE_NAMES))
        for label in diagnostics.X86_64_V2_FEATURE_NAMES:
            self.assertIn(label, cpu_result.params["missing"])

    def test_unreadable_or_empty_cpu_flags_warn_and_do_not_fail(self):
        for flags in (None, set(), frozenset()):
            with self.subTest(flags=flags):
                report = run_linux_cpu(flags=flags)
                cpu_result = by_id(report, "cpu.x86_64_v2")
                self.assertEqual(cpu_result.status, "warn")
                self.assertEqual(cpu_result.severity, "warning")
                self.assertEqual(
                    cpu_result.message_key, "diag.cpu.flags_unknown")
                self.assertEqual(
                    cpu_result.recommendation_key,
                    "diag.cpu.flags_unknown.recommendation")
                self.assertEqual(
                    cpu_result.params, {"source": "/proc/cpuinfo"})
                self.assertEqual(report.exit_code, 0)

    def test_one_full_and_one_incomplete_processor_does_not_report_ok(self):
        subset = FULL_FLAGS - {"popcnt", "lahf_lm"}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cpuinfo"
            path.write_text(
                "processor\t: 0\n"
                "flags\t\t: " + " ".join(sorted(FULL_FLAGS)) + "\n"
                "\n"
                "processor\t: 1\n"
                "flags\t\t: " + " ".join(sorted(subset)) + "\n",
                encoding="utf-8")
            report = diagnostics.run_checks(
                None, None, system="Linux", machine="x86_64",
                cpuinfo_path=path)
            cpu_result = by_id(report, "cpu.x86_64_v2")
            self.assertEqual(cpu_result.status, "fail")
            self.assertEqual(
                cpu_result.data["missing_features"],
                ["POPCNT", "LAHF/SAHF"])
            self.assertEqual(cpu_result.data["processor_count"], 2)
            self.assertEqual(
                cpu_result.data["processor_missing_features"],
                [{"processor": 0, "missing_features": []},
                 {"processor": 1,
                  "missing_features": ["POPCNT", "LAHF/SAHF"]}])
            self.assertEqual(report.exit_code, 1)

    def test_complementary_incomplete_processors_do_not_combine_to_ok(self):
        first = {"pni", "ssse3", "sse4_1", "sse4_2"}
        second = {"popcnt", "cx16", "lahf_lm"}
        self.assertEqual(first | second, FULL_FLAGS)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cpuinfo"
            path.write_text(
                "processor\t: 0\n"
                "flags\t\t: " + " ".join(sorted(first)) + "\n"
                "\n"
                "processor\t: 1\n"
                "flags\t\t: " + " ".join(sorted(second)) + "\n",
                encoding="utf-8")
            report = diagnostics.run_checks(
                None, None, system="Linux", machine="x86_64",
                cpuinfo_path=path)
            cpu_result = by_id(report, "cpu.x86_64_v2")
            self.assertEqual(cpu_result.status, "fail")
            self.assertEqual(
                cpu_result.data["missing_features"],
                list(diagnostics.X86_64_V2_FEATURE_NAMES))
            self.assertEqual(
                len(cpu_result.data["processor_missing_features"]), 2)
            self.assertEqual(report.exit_code, 1)

    def test_injected_per_processor_flags_are_checked_separately(self):
        report = diagnostics.run_checks(
            None, None, system="Linux", machine="x86_64",
            cpu_flags=[FULL_FLAGS, FULL_FLAGS - {"sse4_2"}])
        cpu_result = by_id(report, "cpu.x86_64_v2")
        self.assertEqual(cpu_result.status, "fail")
        self.assertEqual(cpu_result.data["missing_features"], ["SSE4.2"])
        self.assertEqual(cpu_result.data["processor_count"], 2)

        incomplete = diagnostics.run_checks(
            None, None, system="Linux", machine="x86_64",
            cpu_flags=[FULL_FLAGS, None])
        self.assertEqual(
            by_id(incomplete, "cpu.x86_64_v2").status, "warn")

    def test_cpu_flags_read_from_custom_cpuinfo_path(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cpuinfo"
            path.write_text(
                "flags : " + " ".join(sorted(FULL_FLAGS)) + "\n",
                encoding="utf-8")
            report = diagnostics.run_checks(
                None, None, system="Linux", machine="x86_64",
                cpuinfo_path=path)
            self.assertEqual(
                by_id(report, "cpu.x86_64_v2").status, "ok")
            self.assertEqual(by_id(report, "cpu.x86_64_v2").data["architecture"],
                             "x86_64")

    def test_other_architectures_are_unverified_not_banned(self):
        for arch in ("aarch64", "riscv64", "arm64", "ppc64le"):
            with self.subTest(arch=arch):
                report = diagnostics.run_checks(
                    None, None, system="Linux", machine=arch, cpu_flags=None)
                cpu_result = by_id(report, "cpu.architecture")
                self.assertEqual(cpu_result.status, "unverified")
                self.assertEqual(cpu_result.severity, "info")
                self.assertEqual(
                    cpu_result.message_key, "diag.cpu.unverified")
                self.assertEqual(
                    cpu_result.recommendation_key,
                    "diag.cpu.unverified.recommendation")
                self.assertEqual(cpu_result.params, {"arch": arch})
                self.assertEqual(cpu_result.data, {"architecture": arch})
                self.assertEqual(report.exit_code, 0)
                self.assertTrue(report.ok)
                self.assertFalse(any(
                    result.id.startswith("cpu.x86_64")
                    for result in report.results))

    def test_future_check_options_are_accepted(self):
        report = diagnostics.run_checks(
            {}, None, python="/usr/bin/python3",
            setup_venv_requested=False, venv_dir=None, config={},
            system="Linux", machine="x86_64", cpu_flags=FULL_FLAGS)
        self.assertEqual(by_id(report, "cpu.x86_64_v2").status, "ok")

    def test_run_checks_does_not_create_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            env = {
                "HOME": str(root / "home"),
                "XDG_CONFIG_HOME": str(root / "config"),
                "XDG_DATA_HOME": str(root / "data"),
                "XDG_STATE_HOME": str(root / "state"),
                "XDG_CACHE_HOME": str(root / "cache"),
            }
            diagnostics.run_checks(
                env, None, system="Linux", machine="x86_64",
                cpu_flags=FULL_FLAGS)
            self.assertEqual(list(root.iterdir()), [])
            self.assertFalse((root / "home").exists())


class RenderReportTest(unittest.TestCase):
    def setUp(self):
        patcher = patch.object(
            diagnostics, "_desktop_results", return_value=[])
        self.addCleanup(patcher.stop)
        patcher.start()
        environment_patcher = patch.object(
            diagnostics, "_environment_results", return_value=[])
        self.addCleanup(environment_patcher.stop)
        environment_patcher.start()
        qt_patcher = patch.object(
            diagnostics, "_qt_result", return_value=None)
        self.addCleanup(qt_patcher.stop)
        qt_patcher.start()

    def test_render_english_ok_report(self):
        report = run_linux_cpu()
        lines = []
        text = diagnostics.render_report(
            report, lang="en", output=lines.append)
        self.assertEqual(text, "\n".join(lines))
        normalized = " ".join(text.split())
        self.assertEqual(lines[0], "Coinpaper Lite pre-install check")
        self.assertIn(
            "Read-only environment check before installation.", lines)
        self.assertIn("Required checks", lines)
        self.assertIn("[OK] Linux detected.", lines)
        self.assertTrue(any(
            line.startswith("[OK] CPU x86_64 supports the full x86-64-v2 set")
            for line in lines), lines)
        self.assertIn("Summary: passed ", normalized)
        self.assertIn("failed checks 0; root causes 0;", normalized)
        self.assertIn("skipped 1; unverified 0.", normalized)
        self.assertIn("Verdict:", normalized)
        self.assertIn("Next:", normalized)
        self.assertIn(
            "Verdict: No blocking problems found, but skipped checks were "
            "not verified.", normalized)
        self.assertNotIn("All checks passed", normalized)
        self.assertNotIn("Warnings", lines)
        self.assertNotIn("Unverified", lines)
        self.assertNotIn("Coinpaper Lite environment check", lines)

    def test_render_russian_failure_with_recommendation(self):
        report = run_linux_cpu(flags=FULL_FLAGS - {"popcnt"})
        lines = []
        text = diagnostics.render_report(
            report, lang="ru", output=lines.append)
        self.assertEqual(text, "\n".join(lines))
        normalized = " ".join(text.split())
        self.assertEqual(
            lines[0], "Предварительная проверка Coinpaper Lite")
        self.assertIn("Обязательные проверки", lines)
        self.assertIn(
            "[ОШИБКА] В CPU x86_64 отсутствуют", normalized)
        self.assertIn("POPCNT", normalized)
        self.assertIn("Рекомендация: Нужен CPU", normalized)
        self.assertIn(
            "неудачных проверок 1; первопричин 1;", normalized)
        self.assertIn(
            "Вердикт: Установка заблокирована", normalized)
        self.assertIn(
            "Далее: исправьте ошибки и запустите ./install.sh.", normalized)
        self.assertNotIn("Coinpaper Lite pre-install check", lines)

    def test_render_warning_and_unverified_sections(self):
        unknown = run_linux_cpu(flags=None)
        unverified = diagnostics.run_checks(
            None, None, system="Linux", machine="aarch64", cpu_flags=None)
        report = diagnostics.DiagnosticReport([
            by_id(unknown, "os"),
            by_id(unknown, "cpu.x86_64_v2"),
            by_id(unverified, "cpu.architecture"),
        ])
        english = []
        diagnostics.render_report(report, lang="en", output=english.append)
        self.assertIn("Warnings", english)
        self.assertIn("Unverified", english)
        self.assertTrue(any(
            line.startswith("[WARN] CPU feature flags could not be read")
            for line in english), english)
        self.assertTrue(any(
            line.startswith("[UNVERIFIED] Architecture aarch64 is unverified")
            for line in english), english)
        english_text = " ".join(" ".join(english).split())
        self.assertIn("unverified 1.", english_text)
        self.assertIn(
            "Verdict: Installation is not confirmed — unverified conditions",
            english_text)
        self.assertNotIn("All checks passed", english_text)
        russian = []
        diagnostics.render_report(report, lang="ru", output=russian.append)
        self.assertIn("Предупреждения", russian)
        self.assertIn("Не проверено", russian)
        self.assertTrue(any(
            line.startswith("[ВНИМАНИЕ]") for line in russian), russian)
        self.assertTrue(any(
            line.startswith("[НЕ ПРОВЕРЕНО]") for line in russian), russian)
        russian_text = " ".join(" ".join(russian).split())
        self.assertIn("не проверено 1.", russian_text)
        self.assertIn(
            "Вердикт: Установка не подтверждена — непроверенные условия",
            russian_text)
        self.assertNotIn("Все проверки пройдены", russian_text)
        self.assertEqual(report.exit_code, 0)

    def test_render_default_language_uses_config_or_locale(self):
        report = run_linux_cpu()
        with patch.dict(
                os.environ,
                {"LC_ALL": "ru_RU.UTF-8", "LC_MESSAGES": "", "LANG": ""},
                clear=True):
            russian = []
            diagnostics.render_report(report, output=russian.append)
            self.assertIn(
                "Предварительная проверка Coinpaper Lite", russian)
            english = []
            diagnostics.render_report(
                report, lang="en", output=english.append)
            self.assertIn(
                "Coinpaper Lite pre-install check", english)

    def test_render_unknown_language_falls_back_to_english(self):
        report = run_linux_cpu()
        lines = []
        diagnostics.render_report(report, lang="de", output=lines.append)
        self.assertIn("Coinpaper Lite pre-install check", lines)
        self.assertIn("[OK] Linux detected.", lines)

    def test_render_does_not_modify_report(self):
        report = run_linux_cpu(flags=FULL_FLAGS - {"sse4_2"})
        before = report.to_json()
        diagnostics.render_report(report, lang="ru", output=lambda line: None)
        diagnostics.render_report(report, lang="en", output=lambda line: None)
        self.assertEqual(report.to_json(), before)

    def test_render_wraps_to_width_without_truncating_paths(self):
        long_path = "/tmp/" + "/".join(
            f"very-long-segment-{index:02d}" for index in range(12))
        result = diagnostics.CheckResult(
            id="permissions.app",
            group="permissions",
            severity="required",
            status="fail",
            message_key="diag.permissions.denied",
            recommendation_key="diag.permissions.recommendation",
            params={"path": long_path},
            data={"path": long_path},
        )
        report = diagnostics.DiagnosticReport([result])
        counts = {}
        for width in (80, 120):
            lines = []
            text = diagnostics.render_report(
                report, lang="en", output=lines.append, width=width)
            self.assertTrue(
                all(len(line) <= width for line in lines),
                [(len(line), line) for line in lines if len(line) > width])
            self.assertNotIn("...", text)
            self.assertNotIn("…", text)
            self.assertIn(long_path, "".join(
                line.strip() for line in lines))
            counts[width] = len(lines)
        self.assertGreater(counts[80], counts[120])

    def test_wrap_text_long_word_after_full_line_respects_width(self):
        for width in (80, 120):
            with self.subTest(width=width):
                text = "a" * (width - 1) + " " + "/" + "x" * 150
                lines = diagnostics._wrap_text(text, width)
                self.assertLessEqual(len(lines[0]), width)
                self.assertTrue(
                    all(len(line) <= width for line in lines),
                    [(len(line), line) for line in lines
                     if len(line) > width])
                self.assertEqual(
                    "".join(lines).replace(" ", ""),
                    text.replace(" ", ""))

    def test_display_params_localizes_only_size_parameters(self):
        params = {
            "path": "/tmp/1.5 GiB/100 B/python3",
            "python": "/opt/2.0 GiB/bin/python3",
            "free": "7.6 GiB",
            "minimum": "512.0 MiB",
            "recommended": "1.0 GiB",
            "detail": "probe read 7.6 GiB / 100 B",
        }
        russian = diagnostics._display_params(params, "ru")
        self.assertEqual(russian["path"], params["path"])
        self.assertEqual(russian["python"], params["python"])
        self.assertEqual(russian["detail"], params["detail"])
        self.assertEqual(russian["free"], "7,6 ГиБ")
        self.assertEqual(russian["minimum"], "512,0 МиБ")
        self.assertEqual(russian["recommended"], "1,0 ГиБ")
        self.assertEqual(
            diagnostics._display_params(params, "en"), params)

        path = "/tmp/1.5 GiB/100 B/coinpaper-lite"
        report = diagnostics.DiagnosticReport([
            diagnostics.CheckResult(
                id="disk.app",
                group="disk",
                severity="required",
                status="warn",
                message_key="diag.disk.low",
                recommendation_key="diag.disk.recommendation",
                params={
                    "path": path,
                    "free": "600.0 MiB",
                    "minimum": "512.0 MiB",
                    "recommended": "1.0 GiB",
                },
                data={"path": path},
            ),
        ])
        lines = []
        text = diagnostics.render_report(
            report, lang="ru", output=lines.append, width=120)
        self.assertIn(path, text)
        self.assertIn("600,0 МиБ", text)
        self.assertIn("1,0 ГиБ", text)
        self.assertNotIn("1,5 ГиБ", text)
        self.assertNotIn("100 Б", text)

    def test_render_merges_same_python_root_cause(self):
        python_path = "/missing/python3"
        error = f"[Errno 2] file not found: {python_path}"
        report = diagnostics.DiagnosticReport([
            diagnostics.CheckResult(
                id="python.version",
                group="python",
                severity="required",
                status="fail",
                message_key="diag.python.unreadable",
                recommendation_key="diag.python.unreadable.recommendation",
                params={"python": python_path, "error": error},
                data={"python": python_path, "error": error},
            ),
            diagnostics.CheckResult(
                id="pyside6",
                group="pyside6",
                severity="required",
                status="fail",
                message_key="diag.pyside6.missing.python",
                recommendation_key="diag.pyside6.recommendation.python",
                params={"python": python_path, "error": error},
                data={"python": python_path, "error": error},
            ),
        ])
        before = report.to_json()
        for lang, status_label, cause_text, summary_text in (
            ("en", "[FAIL]",
             "Python interpreter /missing/python3 cannot be "
             "used as selected.",
             "failed checks 2; root causes 1;"),
            ("ru", "[ОШИБКА]",
             "Интерпретатор Python /missing/python3 нельзя "
             "использовать в выбранном режиме.",
             "неудачных проверок 2; первопричин 1;"),
        ):
            with self.subTest(lang=lang):
                lines = []
                text = diagnostics.render_report(
                    report, lang=lang, output=lines.append, width=80)
                normalized = " ".join(text.split())
                self.assertEqual(
                    sum(line.startswith(status_label) for line in lines), 1)
                self.assertIn(cause_text, normalized)
                self.assertIn(summary_text, normalized)
                self.assertEqual(text.count(error), 1)
                if lang == "en":
                    self.assertIn("Failed checks:", normalized)
                    self.assertIn("Python environment", normalized)
                    self.assertIn("PySide6/Qt import", normalized)
                    self.assertIn("Details:", normalized)
                else:
                    self.assertIn("Неудачные проверки:", normalized)
                    self.assertIn("окружение Python", normalized)
                    self.assertIn("импорт PySide6/Qt", normalized)
                    self.assertIn("Подробности:", normalized)
        self.assertEqual(report.to_json(), before)

    def test_render_qt_signal_timeout_and_details(self):
        signal_result = diagnostics.CheckResult(
            id="qt",
            group="qt",
            severity="required",
            status="fail",
            message_key="diag.qt.probe_failed",
            recommendation_key="diag.qt.probe_recommendation",
            params={
                "returncode": 0, "signal": 6, "timeout": False,
                "detail": "/usr/bin/python3 exited with -6",
                "graphics_api": None,
            },
            data={
                "returncode": 0, "raw_returncode": -6, "signal": 6,
                "timeout": False, "timed_out": False,
                "timeout_seconds": 15,
                "detail": "/usr/bin/python3 exited with -6",
                "interpreter": "/usr/bin/python3",
                "graphics_api": None, "offscreen": True,
            },
        )
        report = diagnostics.DiagnosticReport([signal_result])
        russian = []
        text = diagnostics.render_report(
            report, lang="ru", output=russian.append, context="doctor")
        normalized = " ".join(text.split())
        self.assertEqual(
            russian[0], "Диагностика установленного Coinpaper Lite")
        self.assertIn(
            "аварийно завершилась по сигналу 6.", normalized)
        self.assertNotIn("False", text)
        self.assertNotIn("True", text)
        self.assertNotIn("код 0", normalized)
        self.assertIn("код возврата -6", normalized)
        self.assertIn("сигнал 6", normalized)
        self.assertIn("тайм-аут нет", normalized)
        self.assertIn("Подробности:", normalized)
        self.assertNotIn("запустив coinpaper-lite doctor", normalized)
        self.assertIn(
            "Вердикт: В установке есть проблемы", normalized)

        timeout_result = diagnostics.CheckResult(
            id="qt",
            group="qt",
            severity="required",
            status="fail",
            message_key="diag.qt.probe_failed",
            recommendation_key="diag.qt.probe_recommendation",
            params={
                "returncode": 0, "signal": 0, "timeout": True,
                "detail": "/usr/bin/python3 timed out",
                "graphics_api": None,
            },
            data={
                "returncode": 0, "raw_returncode": None, "signal": 0,
                "timeout": True, "timed_out": True,
                "timeout_seconds": 15,
                "detail": "/usr/bin/python3 timed out",
                "interpreter": "/usr/bin/python3",
                "graphics_api": None, "offscreen": True,
            },
        )
        english = []
        timeout_text = diagnostics.render_report(
            diagnostics.DiagnosticReport([timeout_result]),
            lang="en", output=english.append, context="check")
        timeout_norm = " ".join(timeout_text.split())
        self.assertIn("timed out after 15 seconds", timeout_norm)
        self.assertIn("timeout yes", timeout_norm)
        self.assertIn(
            "Verdict: Installation is blocked", timeout_norm)
        self.assertNotIn("False", timeout_text)
        self.assertNotIn("True", timeout_text)
        self.assertNotIn("run coinpaper-lite doctor", timeout_norm)

    def test_render_merges_identical_failures_from_disk_and_permissions(self):
        path = "/tmp/linked-directory"
        report = diagnostics.DiagnosticReport([
            diagnostics.CheckResult(
                id="disk.data",
                group="disk",
                severity="required",
                status="fail",
                message_key="diag.permissions.symlink",
                recommendation_key="diag.permissions.symlink.recommendation",
                params={"path": path},
                data={"path": path, "target": "data"},
            ),
            diagnostics.CheckResult(
                id="permissions.data",
                group="permissions",
                severity="required",
                status="fail",
                message_key="diag.permissions.symlink",
                recommendation_key="diag.permissions.symlink.recommendation",
                params={"path": path},
                data={"path": path, "target": "data"},
            ),
        ])
        for lang, status_label, affected, summary, recommendation in (
            ("en", "[FAIL]",
             "Failed checks: disk space, write permissions",
             "failed checks 2; root causes 1;",
             "Replace the symlink with a real directory."),
            ("ru", "[ОШИБКА]",
             "Неудачные проверки: свободное место, права записи",
             "неудачных проверок 2; первопричин 1;",
             "Замените символическую ссылку обычным каталогом."),
        ):
            with self.subTest(lang=lang):
                lines = []
                text = diagnostics.render_report(
                    report, lang=lang, output=lines.append, width=80)
                normalized = " ".join(text.split())
                self.assertEqual(
                    sum(line.startswith(status_label) for line in lines), 1)
                self.assertIn(affected, normalized)
                self.assertIn(summary, normalized)
                self.assertEqual(text.count(recommendation), 1)
                self.assertEqual(text.count(path), 1)

    def test_render_compact_success_and_localized_copy(self):
        results = [
            diagnostics.CheckResult(
                id="os", group="os", severity="required", status="ok",
                message_key="diag.os.linux", params={},
                data={"system": "Linux"}),
        ]
        for module, message_key in (
                ("sqlite3", "diag.python.sqlite_ok"),
                ("ssl", "diag.python.ssl_ok"),
                ("zoneinfo", "diag.python.tz_ok")):
            results.append(diagnostics.CheckResult(
                id="python." + module, group="python",
                severity="required", status="ok",
                message_key=message_key, params={},
                data={"available": True}))
        paths = [
            "/tmp/coinpaper-lite/data",
            "/tmp/coinpaper-lite/config",
            "/tmp/coinpaper-lite/state",
        ]
        for index, path in enumerate(paths):
            results.append(diagnostics.CheckResult(
                id=f"permissions.target{index}", group="permissions",
                severity="required", status="ok",
                message_key="diag.permissions.ok",
                params={"path": path},
                data={"path": path}))
        report = diagnostics.DiagnosticReport(results)
        english = []
        english_text = diagnostics.render_report(
            report, lang="en", output=english.append, width=120)
        english_norm = " ".join(english_text.split())
        self.assertIn(
            "Available Python modules and time zone data: sqlite3, ssl, "
            "zoneinfo.", english_norm)
        self.assertIn(
            "Write access is available for target directories (3).",
            english_norm)
        self.assertNotIn("Write access to ", english_norm)
        for path in paths:
            self.assertIn(path, english_text)
        self.assertIn("Verdict: All checks passed.", english_norm)
        self.assertIn("Next: run ./install.sh to install.", english_norm)

        russian = []
        russian_text = diagnostics.render_report(
            report, lang="ru", output=russian.append, width=120)
        russian_norm = " ".join(russian_text.split())
        self.assertIn("Обнаружена ОС Linux.", russian_norm)
        self.assertIn(
            "Доступные модули Python и данные часовых поясов: sqlite3, "
            "ssl, zoneinfo.", russian_norm)
        self.assertIn(
            "Доступ на запись подтверждён для целевых каталогов (3).",
            russian_norm)
        self.assertIn("Вердикт: Все проверки пройдены.", russian_norm)
        self.assertIn(
            "Далее: запустите ./install.sh для установки.", russian_norm)

        doctor = []
        doctor_text = diagnostics.render_report(
            report, lang="en", output=doctor.append,
            context="doctor", width=120)
        self.assertIn(
            "Coinpaper Lite installation diagnostics", doctor)
        self.assertNotIn(
            "Coinpaper Lite pre-install check", doctor)
        self.assertIn(
            "Verdict: All checks passed.", " ".join(doctor_text.split()))
        self.assertIn(
            "Next: no action is required.", " ".join(doctor_text.split()))


class PythonSelectionDiagnosticsTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.env = {
            "HOME": str(self.root / "home"),
            "XDG_DATA_HOME": str(self.root / "data"),
            "XDG_CONFIG_HOME": str(self.root / "config"),
            "XDG_STATE_HOME": str(self.root / "state"),
            "XDG_CACHE_HOME": str(self.root / "cache"),
        }
        self.default_venv = (
            Path(self.env["XDG_DATA_HOME"]) / "coinpaper-lite-venv")
        self.default_env = python_env()
        self.default_pyside = (
            True, diagnostics.PYSIDE_VERSION, "6.10.0", None)
        self.env_by_python = {
            self.key(sys.executable): self.default_env,
        }
        self.pyside_by_python = {
            self.key(sys.executable): self.default_pyside,
        }

    @staticmethod
    def key(python):
        return os.path.abspath(str(python))

    def set_env(self, python, **changes):
        info = python_env(**changes)
        self.env_by_python[self.key(python)] = info
        return info

    def set_pyside(self, python, *, ok=True,
                   version=diagnostics.PYSIDE_VERSION, error=None):
        if ok and version is None:
            version = diagnostics.PYSIDE_VERSION
        self.pyside_by_python[self.key(python)] = (
            bool(ok),
            version if ok else None,
            "6.10.0" if ok else None,
            error,
        )

    def make_venv(self, path=None, *, state="complete", tainted=False,
                  marker=True, marker_symlink=False):
        path = self.default_venv if path is None else Path(path)
        path.mkdir(parents=True, exist_ok=True)
        bin_dir = path / "bin"
        bin_dir.mkdir(exist_ok=True)
        (bin_dir / "python3").write_text("#!/bin/sh\n")
        marker_path = path / diagnostics.VENV_MARKER
        if marker_symlink:
            if marker_path.exists() or marker_path.is_symlink():
                marker_path.unlink()
            target = path.parent / (path.name + "-marker.json")
            target.write_text(json.dumps({
                "managed_by": "coinpaper-lite",
                "pyside6": diagnostics.PYSIDE_VERSION,
                "state": state,
                "tainted": tainted,
            }) + "\n")
            marker_path.symlink_to(target)
        elif marker:
            marker_path.write_text(json.dumps({
                "managed_by": "coinpaper-lite",
                "pyside6": diagnostics.PYSIDE_VERSION,
                "state": state,
                "tainted": tainted,
            }) + "\n")
        return path

    def _probe_env(self, python, env=None):
        return self.env_by_python.get(
            self.key(python), self.default_env)

    def _probe_py(self, python, env):
        return self.pyside_by_python.get(
            self.key(python), self.default_pyside)

    def run_checks(self, **kwargs):
        with patch.object(
                diagnostics, "probe_python_environment",
                side_effect=self._probe_env), \
                patch.object(
                    diagnostics, "probe_python",
                    side_effect=self._probe_py), \
                patch.object(
                    diagnostics, "_desktop_results",
                    return_value=[]), \
                patch.object(
                    diagnostics, "_environment_results",
                    return_value=[]), \
                patch.object(
                    diagnostics, "_qt_result",
                    return_value=None):
            return diagnostics.run_checks(
                self.env, None, system="Linux", machine="x86_64",
                cpu_flags=FULL_FLAGS, **kwargs)

    def test_min_python_and_system_python_checks_ok(self):
        self.assertEqual(diagnostics.MIN_PYTHON, (3, 10))
        report = self.run_checks()
        self.assertEqual(report.exit_code, 0)
        version = by_id(report, "python.version")
        self.assertEqual(version.status, "ok")
        self.assertEqual(version.severity, "required")
        self.assertEqual(version.message_key, "diag.python.ok")
        self.assertEqual(version.params,
                         {"version": "3.14.10", "minimum": "3.10"})
        self.assertEqual(version.data["python"], sys.executable)
        self.assertEqual(version.data["version"], [3, 14, 10])
        for check_id, key in (
                ("python.sqlite3", "diag.python.sqlite_ok"),
                ("python.ssl", "diag.python.ssl_ok"),
                ("python.zoneinfo", "diag.python.tz_ok")):
            result = by_id(report, check_id)
            self.assertEqual(result.status, "ok")
            self.assertEqual(result.message_key, key)
            self.assertTrue(result.data["available"])
        venv = by_id(report, "python.venv")
        self.assertEqual(venv.status, "skip")
        self.assertEqual(venv.severity, "info")
        self.assertEqual(venv.message_key, "diag.python.venv.not_needed")
        pyside = by_id(report, "pyside6")
        self.assertEqual(pyside.status, "ok")
        self.assertEqual(pyside.message_key, "diag.pyside6.exact")
        self.assertEqual(pyside.params["python"], sys.executable)

    def test_probe_python_environment_current_and_external(self):
        current = diagnostics.probe_python_environment(sys.executable, {})
        self.assertTrue(current["ok"])
        self.assertEqual(len(current["version"]), 3)
        for field in ("sqlite3", "ssl", "zoneinfo", "venv", "ensurepip",
                      "pip"):
            self.assertIsInstance(current[field], bool)
        payload = {
            "version": [3, 11, 2],
            "version_string": "3.11.2",
            "sqlite3": True,
            "ssl": True,
            "zoneinfo": False,
            "venv": True,
            "ensurepip": False,
            "pip": True,
        }
        script = self.root / "fake-python3"
        script.write_text(
            "#!/bin/sh\nprintf '%s\\n' '" + json.dumps(payload) + "'\n")
        script.chmod(0o755)
        external = diagnostics.probe_python_environment(script, {})
        self.assertTrue(external["ok"])
        self.assertEqual(external["version"], (3, 11, 2))
        self.assertEqual(external["version_string"], "3.11.2")
        self.assertTrue(external["sqlite3"])
        self.assertFalse(external["zoneinfo"])
        self.assertFalse(external["ensurepip"])

    def test_explicit_python_unreadable_environment_fails(self):
        candidate = str(self.root / "broken/bin/python3")
        self.set_env(candidate, ok=False, error="cannot execute interpreter")
        self.set_pyside(
            candidate, ok=False, version=None,
            error="cannot execute interpreter")
        report = self.run_checks(python=candidate)
        version = by_id(report, "python.version")
        self.assertEqual(version.status, "fail")
        self.assertEqual(version.message_key, "diag.python.unreadable")
        self.assertEqual(
            version.recommendation_key,
            "diag.python.unreadable.recommendation")
        self.assertIn("cannot execute interpreter", version.params["error"])
        pyside = by_id(report, "pyside6")
        self.assertEqual(pyside.status, "fail")
        self.assertEqual(pyside.message_key, "diag.pyside6.missing.python")
        self.assertEqual(report.exit_code, 1)

    def test_old_python_and_missing_stdlib_fail_and_render_localized(self):
        self.set_env(
            sys.executable, version=(3, 9, 18), sqlite3=False,
            ssl=False, zoneinfo=False)
        report = self.run_checks()
        self.assertEqual(report.exit_code, 1)
        version = by_id(report, "python.version")
        self.assertEqual(version.status, "fail")
        self.assertEqual(version.message_key, "diag.python.too_old")
        self.assertEqual(
            version.recommendation_key,
            "diag.python.too_old.recommendation")
        self.assertEqual(
            version.params, {"version": "3.9.18", "minimum": "3.10"})
        for check_id, message_key, recommendation_key in (
                ("python.sqlite3", "diag.python.sqlite_missing",
                 "diag.python.stdlib.recommendation"),
                ("python.ssl", "diag.python.ssl_missing",
                 "diag.python.stdlib.recommendation"),
                ("python.zoneinfo", "diag.python.tz_missing",
                 "diag.python.tz.recommendation")):
            result = by_id(report, check_id)
            self.assertEqual(result.status, "fail")
            self.assertEqual(result.message_key, message_key)
            self.assertEqual(result.recommendation_key, recommendation_key)
        before = report.to_json()
        english = []
        diagnostics.render_report(
            report, lang="en", output=english.append)
        russian = []
        diagnostics.render_report(
            report, lang="ru", output=russian.append)
        self.assertTrue(any(
            "Python 3.9.18 is older" in line for line in english), english)
        self.assertTrue(any(
            "Python module sqlite3 is unavailable." in line
            for line in english), english)
        self.assertTrue(any(
            "Python 3.9.18 старше" in line for line in russian), russian)
        self.assertTrue(any(
            "Модуль Python sqlite3 недоступен." in line
            for line in russian), russian)
        self.assertEqual(report.to_json(), before)

    def test_default_missing_pyside6_requires_venv_tools(self):
        self.set_pyside(
            sys.executable, ok=False, version=None,
            error="No module named 'PySide6'")
        report = self.run_checks()
        pyside = by_id(report, "pyside6")
        self.assertEqual(pyside.status, "warn")
        self.assertEqual(pyside.severity, "warning")
        self.assertEqual(
            pyside.message_key, "diag.pyside6.missing.default")
        self.assertEqual(
            pyside.recommendation_key,
            "diag.pyside6.recommendation.default")
        self.assertFalse(pyside.data["system_pyside6_ok"])
        venv = by_id(report, "python.venv")
        self.assertEqual(venv.status, "ok")
        self.assertEqual(venv.message_key, "diag.python.venv.ok")
        self.assertTrue(venv.data["needed"])
        self.assertEqual(venv.data["target"], "base")
        self.assertEqual(report.exit_code, 0)
        self.assertFalse(self.default_venv.exists())

        self.set_env(sys.executable, ensurepip=False)
        report = self.run_checks()
        venv = by_id(report, "python.venv")
        self.assertEqual(venv.status, "fail")
        self.assertEqual(venv.message_key, "diag.python.venv.missing")
        self.assertEqual(venv.params, {"missing": "ensurepip"})
        self.assertEqual(
            venv.recommendation_key, "diag.python.venv.recommendation")
        self.assertEqual(report.exit_code, 1)

        self.set_env(sys.executable, venv=False, ensurepip=False)
        report = self.run_checks()
        self.assertEqual(
            by_id(report, "python.venv").data["missing"],
            ["venv", "ensurepip"])
        self.assertEqual(report.exit_code, 1)

    def test_system_pyside6_makes_venv_requirement_unnecessary(self):
        self.set_env(
            sys.executable, venv=False, ensurepip=False, pip=False)
        report = self.run_checks()
        venv = by_id(report, "python.venv")
        self.assertEqual(venv.status, "skip")
        self.assertEqual(venv.severity, "info")
        self.assertEqual(venv.message_key, "diag.python.venv.not_needed")
        self.assertEqual(by_id(report, "pyside6").status, "ok")
        self.assertEqual(report.exit_code, 0)

    def test_explicit_python_exact_mismatch_missing_and_conflict(self):
        candidate = str(self.root / "custom/bin/python3")
        self.set_env(
            candidate, version=(3, 12, 4), venv=False, ensurepip=False,
            pip=False)
        self.set_pyside(candidate)
        self.set_pyside(sys.executable, ok=False, version=None,
                        error="system has no PySide6")
        report = self.run_checks(python=candidate)
        self.assertEqual(by_id(report, "pyside6").status, "ok")
        self.assertEqual(
            by_id(report, "pyside6").message_key, "diag.pyside6.exact")
        self.assertEqual(
            by_id(report, "python.version").data["python"], candidate)
        self.assertEqual(
            by_id(report, "python.version").data["version"], [3, 12, 4])
        self.assertEqual(
            by_id(report, "python.venv").status, "skip")
        self.assertEqual(report.exit_code, 0)

        self.set_pyside(candidate, version="6.11.0")
        report = self.run_checks(python=candidate)
        pyside = by_id(report, "pyside6")
        self.assertEqual(pyside.status, "warn")
        self.assertEqual(
            pyside.message_key, "diag.pyside6.mismatch.python")
        self.assertEqual(
            pyside.params,
            {"version": "6.11.0", "python": candidate,
             "required": diagnostics.PYSIDE_VERSION})
        self.assertIsNone(pyside.recommendation_key)
        self.assertEqual(report.exit_code, 0)

        self.set_pyside(
            candidate, ok=False, version=None, error="cannot import QtQuick")
        report = self.run_checks(python=candidate)
        pyside = by_id(report, "pyside6")
        self.assertEqual(pyside.status, "fail")
        self.assertEqual(
            pyside.message_key, "diag.pyside6.missing.python")
        self.assertEqual(
            pyside.recommendation_key,
            "diag.pyside6.recommendation.python")
        self.assertIn("cannot import QtQuick", pyside.params["error"])
        self.assertEqual(report.exit_code, 1)

        report = self.run_checks(
            python=candidate, setup_venv_requested=True)
        pyside = by_id(report, "pyside6")
        self.assertEqual(pyside.status, "fail")
        self.assertEqual(pyside.message_key, "diag.pyside6.conflict")
        self.assertEqual(
            pyside.recommendation_key,
            "diag.pyside6.recommendation.conflict")
        self.assertEqual(by_id(report, "python.venv").status, "skip")
        self.assertEqual(report.exit_code, 1)

    def test_setup_venv_ignores_system_and_reuses_target(self):
        report = self.run_checks(setup_venv_requested=True)
        pyside = by_id(report, "pyside6")
        self.assertEqual(pyside.status, "warn")
        self.assertEqual(
            pyside.message_key, "diag.pyside6.missing.setup_venv")
        self.assertEqual(pyside.params["venv"], str(self.default_venv))
        self.assertEqual(by_id(report, "python.venv").status, "ok")
        self.assertFalse(self.default_venv.exists())
        self.assertEqual(report.exit_code, 0)

        target = self.make_venv(self.root / "custom-venv")
        target_python = target / "bin/python3"
        self.set_env(target_python, version=(3, 13, 2))
        self.set_pyside(target_python)
        report = self.run_checks(venv_dir=str(target))
        pyside = by_id(report, "pyside6")
        self.assertEqual(pyside.status, "ok")
        self.assertEqual(
            pyside.message_key, "diag.pyside6.venv.ready")
        self.assertTrue(pyside.data["venv_managed"])
        self.assertEqual(pyside.data["marker_state"], "complete")
        self.assertFalse(pyside.data["marker_tainted"])
        self.assertEqual(
            by_id(report, "python.version").data["version"], [3, 13, 2])
        self.assertEqual(
            by_id(report, "python.venv").status, "skip")
        self.assertEqual(report.exit_code, 0)

    def test_existing_managed_venv_ready_tainted_and_broken_marker(self):
        self.set_pyside(sys.executable, ok=False, version=None,
                        error="no system PySide6")
        venv = self.make_venv()
        venv_python = venv / "bin/python3"
        self.set_env(venv_python, version=(3, 13, 1))
        self.set_pyside(venv_python)
        report = self.run_checks()
        pyside = by_id(report, "pyside6")
        self.assertEqual(pyside.status, "ok")
        self.assertEqual(pyside.message_key, "diag.pyside6.venv.ready")
        self.assertEqual(pyside.params["venv"], str(venv))
        self.assertEqual(
            by_id(report, "python.version").data["version"], [3, 13, 1])
        self.assertEqual(by_id(report, "python.venv").status, "skip")
        self.assertEqual(report.exit_code, 0)

        self.make_venv(state="creating", tainted=True)
        report = self.run_checks()
        pyside = by_id(report, "pyside6")
        self.assertEqual(pyside.status, "warn")
        self.assertEqual(pyside.message_key, "diag.pyside6.venv.tainted")
        self.assertEqual(
            pyside.recommendation_key,
            "diag.pyside6.venv.recommendation")
        self.assertTrue(pyside.data["marker_tainted"])
        self.assertEqual(report.exit_code, 0)

        self.make_venv(state="complete", tainted=False)
        self.set_pyside(venv_python, version="6.11.0")
        report = self.run_checks()
        pyside = by_id(report, "pyside6")
        self.assertEqual(pyside.status, "warn")
        self.assertEqual(
            pyside.message_key, "diag.pyside6.venv.needs_setup")
        self.assertEqual(
            pyside.recommendation_key,
            "diag.pyside6.recommendation.default")
        self.assertEqual(by_id(report, "python.venv").status, "ok")
        self.assertEqual(report.exit_code, 0)

        self.set_env(venv_python, pip=False, ensurepip=False)
        report = self.run_checks()
        venv_result = by_id(report, "python.venv")
        self.assertEqual(venv_result.status, "fail")
        self.assertEqual(
            venv_result.params, {"missing": "pip/ensurepip"})
        self.assertEqual(venv_result.data["target"], "virtualenv")
        self.assertEqual(report.exit_code, 1)

        self.set_env(venv_python)
        self.set_pyside(venv_python)
        self.make_venv(marker_symlink=True)
        report = self.run_checks()
        pyside = by_id(report, "pyside6")
        self.assertEqual(pyside.status, "warn")
        self.assertEqual(
            pyside.message_key, "diag.pyside6.venv.marker_error")
        self.assertIn(
            "symbolic link", pyside.params["error"])
        self.assertEqual(report.exit_code, 0)

    def test_venv_path_errors_empty_and_managed_without_python(self):
        real = self.make_venv(self.root / "real-venv")
        link = self.root / "link-venv"
        link.symlink_to(real)
        report = self.run_checks(venv_dir=str(link))
        pyside = by_id(report, "pyside6")
        self.assertEqual(pyside.status, "fail")
        self.assertEqual(
            pyside.message_key, "diag.pyside6.venv.path_error")
        self.assertEqual(
            pyside.recommendation_key,
            "diag.pyside6.venv.recommendation")
        self.assertIn("symlink", pyside.params["error"])
        self.assertEqual(report.exit_code, 1)
        self.assertTrue(link.is_symlink())
        self.assertTrue(real.is_dir())

        foreign = self.root / "foreign"
        foreign.mkdir()
        (foreign / "keep.txt").write_text("keep")
        report = self.run_checks(venv_dir=str(foreign))
        pyside = by_id(report, "pyside6")
        self.assertEqual(pyside.status, "fail")
        self.assertIn("not a virtual environment", pyside.params["error"])
        self.assertTrue((foreign / "keep.txt").is_file())
        self.assertEqual(report.exit_code, 1)

        as_file = self.root / "file-venv"
        as_file.write_text("not a directory")
        report = self.run_checks(venv_dir=str(as_file))
        pyside = by_id(report, "pyside6")
        self.assertEqual(pyside.status, "fail")
        self.assertIn("not a directory", pyside.params["error"])
        self.assertEqual(report.exit_code, 1)

        empty = self.root / "empty-venv"
        empty.mkdir()
        report = self.run_checks(venv_dir=str(empty))
        pyside = by_id(report, "pyside6")
        self.assertEqual(pyside.status, "warn")
        self.assertEqual(
            pyside.message_key, "diag.pyside6.missing.setup_venv")
        self.assertEqual(by_id(report, "python.venv").status, "ok")
        self.assertEqual(list(empty.iterdir()), [])
        self.assertEqual(report.exit_code, 0)

        managed_no_python = self.root / "managed-no-python"
        managed_no_python.mkdir()
        (managed_no_python / diagnostics.VENV_MARKER).write_text(
            json.dumps({
                "managed_by": "coinpaper-lite",
                "pyside6": diagnostics.PYSIDE_VERSION,
                "state": "complete",
                "tainted": False,
            }) + "\n")
        report = self.run_checks(venv_dir=str(managed_no_python))
        pyside = by_id(report, "pyside6")
        self.assertEqual(pyside.status, "warn")
        self.assertEqual(
            pyside.message_key, "diag.pyside6.venv.needs_setup")
        self.assertTrue(pyside.data["marker_tainted"])
        self.assertEqual(report.exit_code, 0)

    def test_default_system_mismatch_and_default_venv_fallback(self):
        self.set_pyside(
            sys.executable, ok=True, version="6.11.0")
        report = self.run_checks()
        pyside = by_id(report, "pyside6")
        self.assertEqual(pyside.status, "warn")
        self.assertEqual(
            pyside.message_key, "diag.pyside6.mismatch.default")
        self.assertEqual(
            pyside.params,
            {"version": "6.11.0", "python": sys.executable,
             "required": diagnostics.PYSIDE_VERSION})
        self.assertEqual(pyside.data["system_pyside6_version"], "6.11.0")
        self.assertEqual(by_id(report, "python.venv").status, "ok")
        self.assertEqual(report.exit_code, 0)

        venv = self.make_venv()
        venv_python = venv / "bin/python3"
        self.set_env(venv_python, version=(3, 13, 3))
        self.set_pyside(venv_python)
        report = self.run_checks()
        pyside = by_id(report, "pyside6")
        self.assertEqual(pyside.status, "ok")
        self.assertEqual(pyside.message_key, "diag.pyside6.venv.ready")
        self.assertEqual(pyside.data["system_pyside6_version"], "6.11.0")
        self.assertEqual(
            by_id(report, "python.version").data["version"], [3, 13, 3])
        self.assertEqual(by_id(report, "python.venv").status, "skip")
        self.assertEqual(report.exit_code, 0)

    def test_python_checks_do_not_write_or_create_venv(self):
        self.set_pyside(
            sys.executable, ok=False, version=None, error="missing")
        before = sorted(
            str(path.relative_to(self.root))
            for path in self.root.rglob("*"))
        report = self.run_checks()
        after = sorted(
            str(path.relative_to(self.root))
            for path in self.root.rglob("*"))
        self.assertEqual(before, after)
        self.assertEqual(before, [])
        self.assertFalse(self.default_venv.exists())
        self.assertEqual(by_id(report, "pyside6").status, "warn")
        self.assertEqual(report.exit_code, 0)

    def test_download_check_glibc_platform_python_and_localized_json(self):
        self.set_pyside(
            sys.executable, ok=False, version=None, error="missing")
        report = self.run_checks()
        download = by_id(report, "pyside6.download")
        self.assertEqual(download.status, "ok")
        self.assertEqual(download.severity, "required")
        self.assertEqual(download.message_key, "diag.pyside6.download.ok")
        self.assertEqual(download.data["target"], "base")
        self.assertEqual(download.data["mode"], "default")
        self.assertEqual(download.data["python"], sys.executable)
        self.assertEqual(report.exit_code, 0)

        self.set_env(sys.executable, libc_version="2.33")
        report = self.run_checks()
        download = by_id(report, "pyside6.download")
        self.assertEqual(download.status, "fail")
        self.assertEqual(download.severity, "required")
        self.assertEqual(
            download.message_key, "diag.pyside6.download.glibc")
        self.assertEqual(
            download.recommendation_key,
            "diag.pyside6.download.recommendation.incompatible")
        self.assertEqual(
            download.params,
            {"required": "6.12.1", "version": "2.33",
             "minimum": "2.34", "platform": "linux_x86_64"})
        self.assertEqual(download.data["reason"], "glibc_too_old")
        self.assertEqual(download.data["required_glibc"], "2.34")
        self.assertEqual(report.exit_code, 1)
        english = []
        russian = []
        diagnostics.render_report(report, lang="en", output=english.append)
        diagnostics.render_report(report, lang="ru", output=russian.append)
        self.assertTrue(any(
            "glibc 2.33 is older than 2.34" in line
            for line in english), english)
        self.assertTrue(any(
            "glibc 2.33 старше 2.34" in line
            for line in russian), russian)
        before_json = report.to_json()
        self.assertEqual(json.loads(before_json), report.as_json())

        self.set_env(
            sys.executable, sysconfig_platform="linux-aarch64",
            platform_machine="aarch64", libc_version="2.38")
        report = self.run_checks()
        download = by_id(report, "pyside6.download")
        self.assertEqual(download.status, "fail")
        self.assertEqual(download.params["minimum"], "2.39")
        self.assertEqual(download.data["required_glibc"], "2.39")
        self.assertEqual(report.exit_code, 1)

        self.set_env(
            sys.executable, sysconfig_platform="linux-aarch64",
            platform_machine="aarch64", libc_version="2.39")
        report = self.run_checks()
        self.assertEqual(by_id(report, "pyside6.download").status, "ok")
        self.assertEqual(report.exit_code, 0)

        self.set_env(
            sys.executable, sysconfig_platform="linux-arm64",
            platform_machine="arm64", libc_version="2.39")
        report = self.run_checks()
        download = by_id(report, "pyside6.download")
        self.assertEqual(download.status, "fail")
        self.assertEqual(
            download.message_key, "diag.pyside6.download.arm64")
        self.assertEqual(download.data["reason"], "arm64_wheel_tag")
        self.assertEqual(report.exit_code, 1)

        self.set_env(
            sys.executable, sysconfig_platform="linux-x86_64",
            platform_machine="x86_64", libc_name="", libc_version="")
        report = self.run_checks()
        download = by_id(report, "pyside6.download")
        self.assertEqual(download.status, "warn")
        self.assertEqual(download.severity, "warning")
        self.assertEqual(
            download.message_key, "diag.pyside6.download.unknown_libc")
        self.assertEqual(
            download.recommendation_key,
            "diag.pyside6.download.recommendation.unknown")
        self.assertEqual(report.exit_code, 0)

        self.set_env(
            sys.executable, version=(3, 16, 0), libc_name="glibc",
            libc_version="2.44")
        report = self.run_checks()
        self.assertEqual(by_id(report, "python.version").status, "ok")
        download = by_id(report, "pyside6.download")
        self.assertEqual(download.status, "fail")
        self.assertEqual(
            download.message_key, "diag.pyside6.download.python")
        self.assertEqual(report.exit_code, 1)

        for version in ((3, 10, 0), (3, 15, 9)):
            with self.subTest(version=version):
                self.set_env(sys.executable, version=version)
                report = self.run_checks()
                self.assertEqual(
                    by_id(report, "pyside6.download").status, "ok")

        self.set_env(
            sys.executable, version=(3, 14, 10), abiflags="t",
            gil_disabled=True)
        report = self.run_checks()
        download = by_id(report, "pyside6.download")
        self.assertEqual(download.status, "fail")
        self.assertEqual(
            download.message_key, "diag.pyside6.download.abi")

    def test_ready_python_and_venv_are_not_blocked_but_reused_venv_is_checked(self):
        self.set_env(sys.executable, libc_version="2.30")
        report = self.run_checks()
        self.assertFalse(any(
            result.id == "pyside6.download" for result in report.results))
        self.assertEqual(by_id(report, "pyside6").status, "ok")
        self.assertEqual(report.exit_code, 0)

        candidate = str(self.root / "custom/bin/python3")
        self.set_env(candidate, libc_version="2.30")
        self.set_pyside(candidate)
        report = self.run_checks(python=candidate)
        self.assertFalse(any(
            result.id == "pyside6.download" for result in report.results))
        self.assertEqual(by_id(report, "pyside6").status, "ok")
        self.assertEqual(report.exit_code, 0)

        self.set_pyside(
            sys.executable, ok=False, version=None, error="missing")
        venv = self.make_venv()
        venv_python = venv / "bin/python3"
        self.set_env(venv_python, libc_version="2.30")
        self.set_pyside(venv_python)
        report = self.run_checks()
        self.assertFalse(any(
            result.id == "pyside6.download" for result in report.results))
        self.assertEqual(
            by_id(report, "pyside6").message_key,
            "diag.pyside6.venv.ready")
        self.assertEqual(report.exit_code, 0)

        self.set_pyside(venv_python, ok=False, version=None, error="missing")
        report = self.run_checks()
        download = by_id(report, "pyside6.download")
        self.assertEqual(download.status, "fail")
        self.assertEqual(download.data["target"], "virtualenv")
        self.assertEqual(download.data["python"], str(venv_python))
        self.assertEqual(report.exit_code, 1)

        self.set_env(sys.executable, libc_version="2.30")
        self.set_env(venv_python, libc_version="2.39")
        report = self.run_checks()
        self.assertEqual(
            by_id(report, "pyside6.download").status, "ok")
        self.assertEqual(
            by_id(report, "pyside6.download").data["target"],
            "virtualenv")
        self.assertEqual(report.exit_code, 0)

    def test_download_check_alternative_source_warns_without_secrets(self):
        secret = "https://user:secret-token@example.invalid/simple"
        self.set_pyside(
            sys.executable, ok=False, version=None, error="missing")
        self.set_env(sys.executable, libc_version="2.30")
        self.env["PIP_INDEX_URL"] = secret
        report = self.run_checks()
        download = by_id(report, "pyside6.download")
        self.assertEqual(download.status, "warn")
        self.assertEqual(
            download.message_key,
            "diag.pyside6.download.alternative_source")
        self.assertEqual(download.data["reason"], "alternative_source")
        self.assertEqual(
            download.data["official_reason"], "glibc_too_old")
        self.assertTrue(download.data["alternative_sources"])
        self.assertEqual(report.exit_code, 0)
        payload = report.to_json()
        self.assertNotIn("secret-token", payload)
        self.assertNotIn("example.invalid", payload)
        english = []
        russian = []
        diagnostics.render_report(report, lang="en", output=english.append)
        diagnostics.render_report(report, lang="ru", output=russian.append)
        text = "\n".join(english + russian)
        self.assertNotIn("secret-token", text)
        self.assertNotIn("example.invalid", text)
        self.assertIn("alternative package source", "\n".join(english))
        self.assertIn("альтернативный источник", "\n".join(russian))

    def test_download_check_target_venv_sources_official_and_devnull(self):
        self.set_pyside(
            sys.executable, ok=False, version=None, error="missing")
        venv = self.make_venv()
        venv_python = venv / "bin/python3"
        aarch64_236 = {
            "sysconfig_platform": "linux-aarch64",
            "platform_machine": "aarch64",
            "libc_name": "glibc",
            "libc_version": "2.36",
        }
        self.set_env(venv_python, **aarch64_236)
        self.set_pyside(venv_python, ok=False, version=None, error="missing")

        report = self.run_checks()
        download = by_id(report, "pyside6.download")
        self.assertEqual(download.status, "fail")
        self.assertEqual(download.data["reason"], "glibc_too_old")
        self.assertEqual(download.data["target"], "virtualenv")
        self.assertEqual(report.exit_code, 1)

        (venv / "pip.conf").write_text(
            "[global]\nfind-links = /local/wheels\n", encoding="utf-8")
        report = self.run_checks()
        download = by_id(report, "pyside6.download")
        self.assertEqual(download.status, "warn")
        self.assertEqual(download.data["reason"], "alternative_source")
        self.assertEqual(download.data["official_reason"], "glibc_too_old")
        self.assertTrue(download.data["alternative_sources"])
        self.assertEqual(report.exit_code, 0)

        (venv / "pip.conf").unlink()
        decoy = self.root / "decoy-venv"
        decoy.mkdir()
        (decoy / "pip.conf").write_text(
            "[global]\nfind-links = /decoy/wheels\n", encoding="utf-8")
        self.env["VIRTUAL_ENV"] = str(decoy)
        report = self.run_checks()
        download = by_id(report, "pyside6.download")
        self.assertEqual(download.status, "fail")
        self.assertEqual(download.data["reason"], "glibc_too_old")
        self.assertEqual(report.exit_code, 1)

        fake_system = self.root / "fake-system"
        (fake_system / "bin").mkdir(parents=True)
        fake_python = fake_system / "bin" / "python3"
        fake_python.write_text("#!/bin/sh\n", encoding="utf-8")
        fake_python.chmod(0o755)
        (fake_system / "pip.conf").write_text(
            "[global]\nfind-links = /fake-system/wheels\n", encoding="utf-8")
        venv_python.unlink()
        venv_python.symlink_to(fake_python)
        report = self.run_checks()
        download = by_id(report, "pyside6.download")
        self.assertEqual(download.status, "fail")
        self.assertEqual(download.data["reason"], "glibc_too_old")
        self.assertEqual(report.exit_code, 1)

        for official in (
                "https://pypi.org/simple",
                "https://pypi.org/simple/"):
            with self.subTest(official_index=official):
                (venv / "pip.conf").write_text(
                    "[global]\nindex-url = " + official + "\n",
                    encoding="utf-8")
                report = self.run_checks()
                download = by_id(report, "pyside6.download")
                self.assertEqual(download.status, "fail")
                self.assertEqual(download.data["reason"], "glibc_too_old")
                self.assertEqual(report.exit_code, 1)

                (venv / "pip.conf").unlink()
                self.env["PIP_INDEX_URL"] = official
                report = self.run_checks()
                download = by_id(report, "pyside6.download")
                self.assertEqual(download.status, "fail")
                self.assertEqual(download.data["reason"], "glibc_too_old")
                self.assertEqual(report.exit_code, 1)
                self.env.pop("PIP_INDEX_URL", None)

        (venv / "pip.conf").write_text(
            "[global]\nfind-links = /local/wheels\n", encoding="utf-8")
        self.env["PIP_CONFIG_FILE"] = os.devnull
        report = self.run_checks()
        download = by_id(report, "pyside6.download")
        self.assertEqual(download.status, "fail")
        self.assertEqual(download.data["reason"], "glibc_too_old")
        self.assertFalse(download.data["alternative_sources"])
        self.assertEqual(report.exit_code, 1)
        self.env.pop("PIP_CONFIG_FILE", None)
        self.env["PIP_INDEX_URL"] = "https://pypi.org/simple/"
        report = self.run_checks()
        download = by_id(report, "pyside6.download")
        self.assertEqual(download.status, "warn")
        self.assertEqual(download.data["reason"], "alternative_source")
        self.assertEqual(report.exit_code, 0)
        self.env.pop("PIP_INDEX_URL", None)

        secret = "https://user:secret-token@example.invalid/simple"
        (venv / "pip.conf").write_text(
            "[global]\nindex-url = " + secret + "\n", encoding="utf-8")
        report = self.run_checks()
        download = by_id(report, "pyside6.download")
        self.assertEqual(download.status, "warn")
        self.assertEqual(download.data["reason"], "alternative_source")
        self.assertNotIn("secret-token", report.to_json())
        text = []
        diagnostics.render_report(report, lang="en", output=text.append)
        self.assertNotIn("secret-token", "\n".join(text))
        self.assertNotIn("example.invalid", "\n".join(text))

    def test_download_check_section_priority_and_invalid_url_safe(self):
        self.set_pyside(
            sys.executable, ok=False, version=None, error="missing")
        venv = self.make_venv()
        venv_python = venv / "bin/python3"
        self.set_env(
            venv_python, sysconfig_platform="linux-aarch64",
            platform_machine="aarch64", libc_name="glibc",
            libc_version="2.36")
        self.set_pyside(venv_python, ok=False, version=None, error="missing")
        user_config = Path(self.env["XDG_CONFIG_HOME"]) / "pip" / "pip.conf"
        user_config.parent.mkdir(parents=True, exist_ok=True)
        target_config = venv / "pip.conf"

        # [install] from the lower-priority user file beats [global] from
        # the higher-priority target venv file.
        user_config.write_text(
            "[install]\nindex-url = https://example.invalid/simple\n",
            encoding="utf-8")
        target_config.write_text(
            "[global]\nindex-url = https://pypi.org/simple/\n",
            encoding="utf-8")
        report = self.run_checks()
        download = by_id(report, "pyside6.download")
        self.assertEqual(download.status, "warn")
        self.assertEqual(download.data["reason"], "alternative_source")
        self.assertEqual(report.exit_code, 0)
        self.assertNotIn(
            "example.invalid", report.to_json())
        lines = []
        diagnostics.render_report(report, lang="ru", output=lines.append)
        self.assertNotIn("example.invalid", "\n".join(lines))

        # Reverse: [install] in the target venv overrides a custom [global].
        user_config.write_text(
            "[global]\nindex-url = https://example.invalid/simple\n",
            encoding="utf-8")
        target_config.write_text(
            "[install]\nindex-url = https://pypi.org/simple/\n",
            encoding="utf-8")
        report = self.run_checks()
        download = by_id(report, "pyside6.download")
        self.assertEqual(download.status, "fail")
        self.assertEqual(download.data["reason"], "glibc_too_old")
        self.assertEqual(report.exit_code, 1)

        # Environment PIP_INDEX_URL is applied last.
        user_config.write_text(
            "[install]\nindex-url = https://example.invalid/simple\n",
            encoding="utf-8")
        target_config.write_text(
            "[global]\nindex-url = https://pypi.org/simple/\n",
            encoding="utf-8")
        self.env["PIP_INDEX_URL"] = "https://pypi.org/simple/"
        report = self.run_checks()
        download = by_id(report, "pyside6.download")
        self.assertEqual(download.status, "fail")
        self.assertEqual(download.data["reason"], "glibc_too_old")
        self.assertEqual(report.exit_code, 1)
        self.env.pop("PIP_INDEX_URL", None)

        for env_key in ("PIP_INDEX_URL", "PIP_EXTRA_INDEX_URL"):
            for invalid in (
                    "https://pypi.org:bad/simple",
                    "https://pypi.org:65536/simple"):
                with self.subTest(key=env_key, invalid=invalid):
                    user_config.write_text(
                        "[global]\nindex-url = https://pypi.org/simple/\n",
                        encoding="utf-8")
                    target_config.write_text(
                        "[install]\nindex-url = https://pypi.org/simple/\n",
                        encoding="utf-8")
                    self.env[env_key] = invalid
                    report = self.run_checks()
                    download = by_id(report, "pyside6.download")
                    self.assertEqual(download.status, "warn")
                    self.assertEqual(
                        download.data["reason"], "alternative_source")
                    self.assertEqual(report.exit_code, 0)
                    payload = report.to_json()
                    lines = []
                    diagnostics.render_report(
                        report, lang="en", output=lines.append)
                    rendered = "\n".join(lines)
                    for fragment in (
                            "pypi.org:bad", ":bad", "65536"):
                        self.assertNotIn(fragment, payload)
                        self.assertNotIn(fragment, rendered)
                    self.env.pop(env_key, None)


class DiskAndPermissionsDiagnosticsTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.env = {
            "HOME": str(self.root / "home"),
            "XDG_DATA_HOME": str(self.root / "data"),
            "XDG_CONFIG_HOME": str(self.root / "config"),
            "XDG_STATE_HOME": str(self.root / "state"),
            "XDG_CACHE_HOME": str(self.root / "cache"),
        }
        for key in ("XDG_DATA_HOME", "XDG_CONFIG_HOME",
                    "XDG_STATE_HOME", "XDG_CACHE_HOME"):
            Path(self.env[key]).mkdir(parents=True)
        self.default_venv = (
            Path(self.env["XDG_DATA_HOME"]) / "coinpaper-lite-venv")
        self.default_env = python_env()
        self.default_pyside = (
            True, diagnostics.PYSIDE_VERSION, "6.10.0", None)
        self.env_by_python = {
            self.key(sys.executable): self.default_env,
        }
        self.pyside_by_python = {
            self.key(sys.executable): self.default_pyside,
        }
        self.disk_calls = []

    @staticmethod
    def key(python):
        return os.path.abspath(str(python))

    def set_pyside(self, python, *, ok=True,
                   version=diagnostics.PYSIDE_VERSION, error=None):
        if ok and version is None:
            version = diagnostics.PYSIDE_VERSION
        self.pyside_by_python[self.key(python)] = (
            bool(ok),
            version if ok else None,
            "6.10.0" if ok else None,
            error,
        )

    def make_venv(self, path, *, state="complete", tainted=False):
        path = Path(path)
        path.mkdir(parents=True, exist_ok=True)
        bin_dir = path / "bin"
        bin_dir.mkdir(exist_ok=True)
        (bin_dir / "python3").write_text("#!/bin/sh\n")
        (path / diagnostics.VENV_MARKER).write_text(json.dumps({
            "managed_by": "coinpaper-lite",
            "pyside6": diagnostics.PYSIDE_VERSION,
            "state": state,
            "tainted": tainted,
        }) + "\n")
        return path

    def _probe_env(self, python, env=None):
        return self.env_by_python.get(
            self.key(python), self.default_env)

    def _probe_py(self, python, env):
        return self.pyside_by_python.get(
            self.key(python), self.default_pyside)

    def run_checks(self, **kwargs):
        with patch.object(
                diagnostics, "probe_python_environment",
                side_effect=self._probe_env), \
                patch.object(
                    diagnostics, "probe_python",
                    side_effect=self._probe_py), \
                patch.object(
                    diagnostics, "_desktop_results",
                    return_value=[]), \
                patch.object(
                    diagnostics, "_environment_results",
                    return_value=[]), \
                patch.object(
                    diagnostics, "_qt_result",
                    return_value=None):
            return diagnostics.run_checks(
                self.env, None, system="Linux", machine="x86_64",
                cpu_flags=FULL_FLAGS, **kwargs)

    @staticmethod
    def usage(free):
        return SimpleNamespace(
            total=free + 1024 * 1024, used=1024 * 1024, free=free)

    def disk_usage_for(self, mapping, default_free=10 * 1024 ** 3):
        def fake(path):
            self.disk_calls.append(str(path))
            free = mapping.get(str(path), default_free)
            if isinstance(free, BaseException):
                raise free
            return self.usage(free)
        return fake

    def device_for(self, mapping=None, default=1):
        mapping = mapping or {}

        def fake(path):
            return mapping.get(str(path), default)

        return fake

    def patch_devices(self, mapping=None, default=1):
        return patch.object(
            diagnostics, "_filesystem_device",
            side_effect=self.device_for(mapping, default))

    def test_disk_check_uses_each_target_filesystem_and_thresholds(self):
        venv_parent = self.root / "venv-partition"
        venv_parent.mkdir()
        venv_target = venv_parent / "coinpaper-lite-venv"
        app_path = Path(self.env["XDG_DATA_HOME"]) / "coinpaper-lite"
        config_path = Path(self.env["XDG_CONFIG_HOME"]) / "coinpaper-lite"
        state_path = Path(self.env["XDG_STATE_HOME"]) / "coinpaper-lite"
        cache_path = Path(self.env["XDG_CACHE_HOME"]) / "coinpaper-lite"
        app_req = diagnostics.DISK_REQUIREMENTS["app"]
        venv_req = diagnostics.DISK_REQUIREMENTS["venv"]
        config_req = diagnostics.DISK_REQUIREMENTS["config"]
        state_req = diagnostics.DISK_REQUIREMENTS["state"]
        cache_req = diagnostics.DISK_REQUIREMENTS["cache"]
        mapping = {
            str(app_path.parent): app_req["minimum"] // 2,
            str(venv_parent): 600 * diagnostics.MIB,
            str(config_path.parent): config_req["recommended"],
            str(state_path.parent): state_req["minimum"] // 2,
            str(cache_path.parent): cache_req["minimum"],
        }
        devices = {
            str(app_path.parent): 1,
            str(venv_parent): 2,
            str(config_path.parent): 3,
            str(state_path.parent): 4,
            str(cache_path.parent): 5,
        }
        with self.patch_devices(devices), patch.object(
                diagnostics.shutil, "disk_usage",
                side_effect=self.disk_usage_for(mapping)):
            report = self.run_checks(venv_dir=str(venv_target))
        self.assertEqual(report.exit_code, 1)
        self.assertEqual(
            set(self.disk_calls),
            {str(app_path.parent), str(venv_parent),
             str(config_path.parent), str(state_path.parent),
             str(cache_path.parent)})

        app = by_id(report, "disk.app")
        self.assertEqual(app.status, "fail")
        self.assertEqual(app.severity, "required")
        self.assertEqual(app.message_key, "diag.disk.insufficient")
        self.assertEqual(
            app.recommendation_key, "diag.disk.recommendation")
        self.assertEqual(app.data["target"], "app")
        self.assertEqual(app.data["path"], str(app_path))
        self.assertEqual(app.data["targets"], ["app"])
        self.assertEqual(app.data["st_dev"], 1)
        self.assertEqual(app.data["filesystem_path"], str(app_path.parent))
        self.assertEqual(
            app.data["free_bytes"], app_req["minimum"] // 2)
        self.assertEqual(app.data["minimum_bytes"], app_req["minimum"])
        self.assertEqual(
            app.data["recommended_bytes"], app_req["recommended"])
        self.assertFalse(app.data["reused"])

        venv = by_id(report, "disk.venv")
        self.assertEqual(venv.status, "warn")
        self.assertEqual(venv.severity, "warning")
        self.assertEqual(venv.message_key, "diag.disk.low")
        self.assertEqual(
            venv.recommendation_key, "diag.disk.recommendation")
        self.assertEqual(venv.data["filesystem_path"], str(venv_parent))
        self.assertEqual(venv.data["targets"], ["venv"])
        self.assertEqual(venv.data["st_dev"], 2)
        self.assertEqual(venv.data["free_bytes"], 600 * diagnostics.MIB)
        self.assertEqual(venv.data["minimum_bytes"], venv_req["minimum"])
        self.assertEqual(
            venv.data["recommended_bytes"], venv_req["recommended"])

        config = by_id(report, "disk.config")
        self.assertEqual(config.status, "ok")
        self.assertEqual(config.message_key, "diag.disk.ok")
        self.assertEqual(config.data["st_dev"], 3)
        self.assertEqual(
            config.data["free_bytes"], config_req["recommended"])

        state = by_id(report, "disk.state")
        self.assertEqual(state.status, "fail")
        self.assertEqual(state.message_key, "diag.disk.insufficient")
        self.assertEqual(state.data["st_dev"], 4)

        cache = by_id(report, "disk.cache")
        self.assertEqual(cache.status, "warn")
        self.assertEqual(cache.message_key, "diag.disk.low")
        self.assertEqual(cache.data["st_dev"], 5)
        self.assertEqual(
            cache.data["free_bytes"], cache_req["minimum"])

        english = []
        diagnostics.render_report(
            report, lang="en", output=english.append)
        russian = []
        diagnostics.render_report(
            report, lang="ru", output=russian.append)
        english_text = " ".join(" ".join(english).split())
        russian_text = " ".join(" ".join(russian).split())
        self.assertIn("is available at", english_text)
        self.assertIn("at least", english_text)
        self.assertIn("Enough free space at", english_text)
        self.assertIn("свободно только", russian_text)
        self.assertIn("требуется как минимум", russian_text)
        self.assertIn("достаточно свободного места", russian_text)

    def test_disk_usage_error_is_warning_and_localized(self):
        app_path = Path(self.env["XDG_DATA_HOME"]) / "coinpaper-lite"
        mapping = {
            str(app_path.parent): OSError("cannot read usage"),
        }
        with self.patch_devices(), patch.object(
                diagnostics.shutil, "disk_usage",
                side_effect=self.disk_usage_for(mapping)):
            report = self.run_checks()
        app = disk_group_for(report, "app")
        self.assertEqual(
            app.id, "disk.app+config+state+cache")
        self.assertEqual(app.status, "warn")
        self.assertEqual(app.severity, "warning")
        self.assertEqual(app.message_key, "diag.disk.unavailable")
        self.assertEqual(
            app.recommendation_key,
            "diag.disk.unavailable.recommendation")
        self.assertIsNone(app.data["free_bytes"])
        self.assertIn("cannot read usage", app.params["error"])
        self.assertEqual(
            app.data["targets"],
            ["app", "config", "state", "cache"])
        self.assertEqual(self.disk_calls, [str(app_path.parent)])
        self.assertEqual(report.exit_code, 0)
        english = []
        diagnostics.render_report(
            report, lang="en", output=english.append)
        russian = []
        diagnostics.render_report(
            report, lang="ru", output=russian.append)
        self.assertTrue(any(
            "Could not read free disk space" in line
            for line in english), english)
        self.assertTrue(any(
            "Не удалось определить свободное место" in line
            for line in russian), russian)

    def test_permissions_denied_for_xdg_parents_and_existing_targets(self):
        data_dir = Path(self.env["XDG_DATA_HOME"])
        state_dir = Path(self.env["XDG_STATE_HOME"])
        app_path = data_dir / "coinpaper-lite"
        app_path.mkdir()
        denied = {str(data_dir), str(state_dir)}
        with patch.object(
                diagnostics.shutil, "disk_usage",
                side_effect=self.disk_usage_for({})), \
                patch.object(
                    diagnostics, "_directory_writable",
                    side_effect=lambda path: str(path) not in denied):
            report = self.run_checks()
        self.assertEqual(report.exit_code, 1)
        app = by_id(report, "permissions.app")
        self.assertEqual(app.status, "fail")
        self.assertEqual(app.severity, "required")
        self.assertEqual(app.message_key, "diag.permissions.denied")
        self.assertEqual(
            app.recommendation_key, "diag.permissions.recommendation")
        self.assertEqual(app.params["path"], str(data_dir))
        self.assertEqual(app.data["target"], "app")
        self.assertEqual(app.data["path"], str(app_path))
        self.assertEqual(app.data["write_path"], str(data_dir))
        self.assertEqual(app.data["checked_paths"], [str(data_dir)])
        state = by_id(report, "permissions.state")
        self.assertEqual(state.status, "fail")
        self.assertEqual(state.params["path"], str(state_dir))
        self.assertEqual(
            by_id(report, "permissions.config").status, "ok")
        self.assertEqual(
            by_id(report, "permissions.config").message_key,
            "diag.permissions.ok")
        self.assertEqual(
            by_id(report, "permissions.cache").status, "ok")
        self.assertFalse(any(
            result.id == "permissions.venv" for result in report.results))
        english = []
        diagnostics.render_report(
            report, lang="en", output=english.append)
        russian = []
        diagnostics.render_report(
            report, lang="ru", output=russian.append)
        self.assertTrue(any(
            "Directory " + str(data_dir) + " is not writable." in line
            for line in english), english)
        self.assertTrue(any(
            "Каталог " + str(data_dir) + " недоступен для записи." in line
            for line in russian), russian)

        config_path = Path(self.env["XDG_CONFIG_HOME"]) / "coinpaper-lite"
        config_path.mkdir()
        denied = {str(config_path)}
        with patch.object(
                diagnostics.shutil, "disk_usage",
                side_effect=self.disk_usage_for({})), \
                patch.object(
                    diagnostics, "_directory_writable",
                    side_effect=lambda path: str(path) not in denied):
            report = self.run_checks()
        config = by_id(report, "permissions.config")
        self.assertEqual(config.status, "fail")
        self.assertEqual(config.params["path"], str(config_path))
        self.assertEqual(config.data["write_path"], str(config_path))

    def test_reused_existing_venv_needs_no_download_or_write_space(self):
        target_parent = self.root / "venv-partition"
        target_parent.mkdir()
        target = self.make_venv(target_parent / "coinpaper-lite-venv")
        target_python = target / "bin/python3"
        self.env_by_python[self.key(target_python)] = python_env(
            version=(3, 13, 1))
        self.set_pyside(sys.executable, ok=False, version=None,
                        error="no system PySide6")
        self.set_pyside(target_python)
        mapping = {
            str(target): 0,
            str(target_parent): 0,
        }
        denied = {str(target), str(target_parent)}
        devices = {
            str(target): 2,
        }
        with self.patch_devices(devices, default=1), patch.object(
                diagnostics.shutil, "disk_usage",
                side_effect=self.disk_usage_for(mapping)), \
                patch.object(
                    diagnostics, "_directory_writable",
                    side_effect=lambda path: str(path) not in denied):
            report = self.run_checks(venv_dir=str(target))
        venv_disk = by_id(report, "disk.venv")
        self.assertEqual(venv_disk.status, "ok")
        self.assertEqual(venv_disk.severity, "info")
        self.assertEqual(venv_disk.message_key, "diag.disk.reused")
        self.assertTrue(venv_disk.data["reused"])
        self.assertEqual(venv_disk.data["targets"], ["venv"])
        self.assertEqual(venv_disk.data["st_dev"], 2)
        self.assertEqual(venv_disk.data["free_bytes"], 0)
        self.assertEqual(
            venv_disk.data["filesystem_path"], str(target))
        self.assertEqual(venv_disk.data["minimum_bytes"], 0)
        self.assertEqual(venv_disk.data["recommended_bytes"], 0)
        venv_permissions = by_id(report, "permissions.venv")
        self.assertEqual(venv_permissions.status, "ok")
        self.assertEqual(venv_permissions.severity, "info")
        self.assertEqual(
            venv_permissions.message_key,
            "diag.permissions.venv_reused")
        self.assertTrue(venv_permissions.data["reused"])
        self.assertFalse(venv_permissions.data["needs_write"])
        self.assertIn(str(target), self.disk_calls)
        self.assertNotIn(str(target_parent), self.disk_calls)
        shared = disk_group_for(report, "app")
        self.assertEqual(
            shared.id, "disk.app+config+state+cache")
        self.assertEqual(shared.status, "ok")
        self.assertEqual(
            shared.data["targets"],
            ["app", "config", "state", "cache"])
        self.assertEqual(by_id(report, "pyside6").status, "ok")
        self.assertEqual(report.exit_code, 0)

    def test_new_venv_requires_full_download_space(self):
        target_parent = self.root / "new-venv-partition"
        target_parent.mkdir()
        target = target_parent / "coinpaper-lite-venv"
        self.set_pyside(sys.executable, ok=False, version=None,
                        error="no system PySide6")
        mapping = {
            str(target_parent): 100 * diagnostics.MIB,
        }
        devices = {
            str(target_parent): 2,
        }
        with self.patch_devices(devices, default=1), patch.object(
                diagnostics.shutil, "disk_usage",
                side_effect=self.disk_usage_for(mapping)):
            report = self.run_checks(venv_dir=str(target))
        venv_disk = by_id(report, "disk.venv")
        self.assertEqual(venv_disk.status, "fail")
        self.assertEqual(
            venv_disk.message_key, "diag.disk.insufficient")
        self.assertEqual(
            venv_disk.data["filesystem_path"], str(target_parent))
        self.assertEqual(venv_disk.data["targets"], ["venv"])
        self.assertEqual(venv_disk.data["st_dev"], 2)
        self.assertEqual(
            venv_disk.data["minimum_bytes"],
            diagnostics.DISK_REQUIREMENTS["venv"]["minimum"])
        self.assertEqual(
            by_id(report, "permissions.venv").status, "ok")
        self.assertFalse(target.exists())
        self.assertEqual(report.exit_code, 1)

    def test_system_pyside6_omits_venv_disk_and_permission_checks(self):
        with self.patch_devices(), patch.object(
                diagnostics.shutil, "disk_usage",
                side_effect=self.disk_usage_for({})):
            report = self.run_checks()
        self.assertFalse(any(
            result.id in ("disk.venv", "permissions.venv")
            for result in report.results))
        disk_results = [
            result for result in report.results
            if result.group == "disk"]
        self.assertEqual(len(disk_results), 1)
        shared = disk_results[0]
        self.assertEqual(
            shared.id, "disk.app+config+state+cache")
        self.assertEqual(
            shared.data["targets"],
            ["app", "config", "state", "cache"])
        for target in ("app", "config", "state", "cache"):
            self.assertEqual(disk_group_for(report, target).status, "ok")
            self.assertEqual(
                by_id(report, "permissions." + target).status, "ok")
        self.assertEqual(report.exit_code, 0)

    def test_diagnostics_do_not_create_paths_or_change_permissions(self):
        absent = self.root / "absent"
        self.env = {
            "HOME": str(absent / "home"),
            "XDG_DATA_HOME": str(absent / "data"),
            "XDG_CONFIG_HOME": str(absent / "config"),
            "XDG_STATE_HOME": str(absent / "state"),
            "XDG_CACHE_HOME": str(absent / "cache"),
        }

        def snapshot():
            entries = []
            for path in [self.root] + sorted(self.root.rglob("*")):
                try:
                    info = path.lstat()
                except OSError:
                    continue
                entries.append((
                    str(path.relative_to(self.root)),
                    stat.S_IMODE(info.st_mode),
                    info.st_size if path.is_file() else None,
                ))
            return entries

        before = snapshot()
        with self.patch_devices(), patch.object(
                diagnostics.shutil, "disk_usage",
                side_effect=self.disk_usage_for({})), \
                patch.object(
                    diagnostics, "_directory_writable",
                    return_value=True):
            report = self.run_checks(setup_venv_requested=True)
        self.assertEqual(snapshot(), before)
        self.assertFalse((absent / "data").exists())
        self.assertFalse((absent / "config").exists())
        self.assertFalse((absent / "state").exists())
        self.assertFalse((absent / "cache").exists())
        self.assertFalse(
            (absent / "data/coinpaper-lite-venv").exists())
        self.assertEqual(report.exit_code, 0)
        disk_results = [
            result for result in report.results
            if result.group == "disk"]
        self.assertEqual(len(disk_results), 1)
        group = disk_results[0]
        self.assertEqual(
            group.id, "disk.app+venv+config+state+cache")
        self.assertEqual(
            group.data["targets"],
            ["app", "venv", "config", "state", "cache"])
        expected_minimum = sum(
            diagnostics.DISK_REQUIREMENTS[target]["minimum"]
            for target in ("app", "venv", "config", "state", "cache"))
        expected_recommended = sum(
            diagnostics.DISK_REQUIREMENTS[target]["recommended"]
            for target in ("app", "venv", "config", "state", "cache"))
        self.assertEqual(
            group.data["minimum_bytes"], expected_minimum)
        self.assertEqual(
            group.data["recommended_bytes"], expected_recommended)
        self.assertEqual(group.status, "ok")
        for target in ("app", "venv", "config", "state", "cache"):
            self.assertEqual(disk_group_for(report, target).status, "ok")
            self.assertEqual(
                by_id(report, "permissions." + target).status, "ok")

    def test_shared_filesystem_sums_requirements(self):
        data_dir = Path(self.env["XDG_DATA_HOME"])
        targets = ("app", "config", "state", "cache")
        expected_minimum = sum(
            diagnostics.DISK_REQUIREMENTS[target]["minimum"]
            for target in targets)
        expected_recommended = sum(
            diagnostics.DISK_REQUIREMENTS[target]["recommended"]
            for target in targets)
        self.assertLess(expected_minimum, expected_recommended)
        cases = (
            (expected_minimum - 1, "fail",
             "diag.disk.insufficient", 1),
            (expected_minimum, "warn",
             "diag.disk.low", 0),
            (expected_recommended, "ok",
             "diag.disk.ok", 0),
        )
        for free, status, message_key, exit_code in cases:
            self.disk_calls.clear()
            with self.patch_devices(), patch.object(
                    diagnostics.shutil, "disk_usage",
                    side_effect=self.disk_usage_for({
                        str(data_dir): free,
                    })):
                report = self.run_checks()
            disk_results = [
                result for result in report.results
                if result.group == "disk"]
            self.assertEqual(len(disk_results), 1)
            group = disk_results[0]
            self.assertEqual(
                group.id, "disk.app+config+state+cache")
            self.assertEqual(
                group.data["targets"], list(targets))
            self.assertEqual(
                group.data["minimum_bytes"], expected_minimum)
            self.assertEqual(
                group.data["recommended_bytes"], expected_recommended)
            self.assertEqual(group.data["free_bytes"], free)
            self.assertEqual(group.data["st_dev"], 1)
            self.assertEqual(
                group.data["filesystem_path"], str(data_dir))
            self.assertEqual(group.status, status)
            self.assertEqual(group.message_key, message_key)
            self.assertEqual(self.disk_calls, [str(data_dir)])
            self.assertEqual(report.exit_code, exit_code)
            for target in targets:
                self.assertEqual(
                    by_id(report, "permissions." + target).status, "ok")

    def test_shared_filesystem_reused_venv_contributes_zero(self):
        venv = self.make_venv(self.default_venv)
        venv_python = venv / "bin/python3"
        self.env_by_python[self.key(venv_python)] = python_env(
            version=(3, 13, 1))
        self.set_pyside(sys.executable, ok=False, version=None,
                        error="no system PySide6")
        self.set_pyside(venv_python)
        data_dir = Path(self.env["XDG_DATA_HOME"])
        targets = ("app", "config", "state", "cache")
        expected_minimum = sum(
            diagnostics.DISK_REQUIREMENTS[target]["minimum"]
            for target in targets)
        expected_recommended = sum(
            diagnostics.DISK_REQUIREMENTS[target]["recommended"]
            for target in targets)
        free = expected_minimum + 10 * diagnostics.MIB
        self.assertLess(free, expected_recommended)
        with self.patch_devices(), patch.object(
                diagnostics.shutil, "disk_usage",
                side_effect=self.disk_usage_for({
                    str(data_dir): free,
                })):
            report = self.run_checks()
        disk_results = [
            result for result in report.results
            if result.group == "disk"]
        self.assertEqual(len(disk_results), 1)
        group = disk_results[0]
        self.assertEqual(
            group.id, "disk.app+venv+config+state+cache")
        self.assertEqual(
            group.data["targets"],
            ["app", "venv", "config", "state", "cache"])
        self.assertEqual(
            group.data["minimum_bytes"], expected_minimum)
        self.assertEqual(
            group.data["recommended_bytes"], expected_recommended)
        self.assertFalse(group.data["reused"])
        entries = {
            entry["target"]: entry for entry in group.data["entries"]}
        self.assertTrue(entries["venv"]["reused"])
        self.assertEqual(entries["venv"]["minimum_bytes"], 0)
        self.assertEqual(entries["venv"]["recommended_bytes"], 0)
        self.assertEqual(group.status, "warn")
        self.assertEqual(group.message_key, "diag.disk.low")
        self.assertEqual(self.disk_calls, [str(data_dir)])
        venv_permissions = by_id(report, "permissions.venv")
        self.assertEqual(venv_permissions.status, "ok")
        self.assertEqual(
            venv_permissions.message_key,
            "diag.permissions.venv_reused")
        self.assertEqual(report.exit_code, 0)

    def test_direct_target_symlinks_fail_for_all_targets(self):
        real_root = self.root / "real-targets"
        real_root.mkdir()
        targets = {
            "app": Path(self.env["XDG_DATA_HOME"]) / "coinpaper-lite",
            "config": Path(self.env["XDG_CONFIG_HOME"]) / "coinpaper-lite",
            "state": Path(self.env["XDG_STATE_HOME"]) / "coinpaper-lite",
            "cache": Path(self.env["XDG_CACHE_HOME"]) / "coinpaper-lite",
        }
        for target, path in targets.items():
            real = real_root / target
            real.mkdir()
            path.symlink_to(real)
        with self.patch_devices(), patch.object(
                diagnostics.shutil, "disk_usage",
                side_effect=self.disk_usage_for({})), patch.object(
                    diagnostics, "_directory_writable",
                    return_value=True):
            report = self.run_checks()
        self.assertEqual(report.exit_code, 1)
        self.assertEqual(self.disk_calls, [])
        for target, path in targets.items():
            permissions = by_id(report, "permissions." + target)
            self.assertEqual(permissions.status, "fail")
            self.assertEqual(permissions.severity, "required")
            self.assertEqual(
                permissions.message_key, "diag.permissions.symlink")
            self.assertEqual(
                permissions.recommendation_key,
                "diag.permissions.symlink.recommendation")
            self.assertEqual(permissions.params["path"], str(path))
            self.assertEqual(permissions.data["reason"], "symlink")
            disk = by_id(report, "disk." + target)
            self.assertEqual(disk.status, "fail")
            self.assertEqual(disk.severity, "required")
            self.assertEqual(
                disk.message_key, "diag.permissions.symlink")
            self.assertEqual(
                disk.recommendation_key,
                "diag.permissions.symlink.recommendation")
            self.assertEqual(disk.params["path"], str(path))
            self.assertEqual(disk.data["reason"], "symlink")
            self.assertEqual(disk.data["targets"], [target])
            self.assertTrue(path.is_symlink())
            self.assertTrue((real_root / target).is_dir())
        before = report.to_json()
        english = []
        diagnostics.render_report(
            report, lang="en", output=english.append)
        russian = []
        diagnostics.render_report(
            report, lang="ru", output=russian.append)
        english_text = " ".join(" ".join(english).split())
        russian_text = " ".join(" ".join(russian).split())
        self.assertIn("Refusing symlinked directory:", english_text)
        self.assertIn(
            "является символической ссылкой.", russian_text)
        self.assertEqual(report.to_json(), before)

    def test_allowed_parent_symlinks_remain_valid(self):
        base = self.root / "parent-links"
        base.mkdir()
        new_env = {"HOME": str(base / "home")}
        for key, name in (
                ("XDG_DATA_HOME", "data"),
                ("XDG_CONFIG_HOME", "config"),
                ("XDG_STATE_HOME", "state"),
                ("XDG_CACHE_HOME", "cache")):
            real = base / ("real-" + name)
            real.mkdir()
            link = base / name
            link.symlink_to(real)
            new_env[key] = str(link)
        self.env = new_env
        app_dir = Path(new_env["XDG_DATA_HOME"]) / "coinpaper-lite"
        app_dir.mkdir()
        venv_parent_real = base / "real-venv"
        venv_parent_real.mkdir()
        venv_parent_link = base / "venv"
        venv_parent_link.symlink_to(venv_parent_real)
        venv_target = venv_parent_link / "coinpaper-lite-venv"
        self.set_pyside(sys.executable, ok=False, version=None,
                        error="no system PySide6")
        with self.patch_devices(), patch.object(
                diagnostics.shutil, "disk_usage",
                side_effect=self.disk_usage_for({})), patch.object(
                    diagnostics, "_directory_writable",
                    return_value=True):
            report = self.run_checks(venv_dir=str(venv_target))
        self.assertFalse(app_dir.is_symlink())
        self.assertTrue(
            Path(new_env["XDG_DATA_HOME"]).is_symlink())
        for target in ("app", "config", "state", "cache"):
            permissions = by_id(report, "permissions." + target)
            self.assertEqual(permissions.status, "ok", target)
            self.assertEqual(
                permissions.message_key, "diag.permissions.ok")
        venv_permissions = by_id(report, "permissions.venv")
        self.assertEqual(venv_permissions.status, "ok")
        self.assertEqual(
            venv_permissions.message_key, "diag.permissions.ok")
        for target in ("app", "venv", "config", "state", "cache"):
            self.assertEqual(
                disk_group_for(report, target).status, "ok")
        pyside = by_id(report, "pyside6")
        self.assertEqual(pyside.status, "warn")
        self.assertEqual(
            pyside.message_key, "diag.pyside6.missing.setup_venv")
        self.assertFalse(venv_target.exists())
        self.assertEqual(report.exit_code, 0)


class DesktopDiagnosticsTest(unittest.TestCase):
    ALLOWED_COMMANDS = {
        ("gsettings", "list-keys", "org.gnome.desktop.background"),
        ("gsettings", "list-keys", "org.cinnamon.desktop.background"),
        ("gsettings", "list-keys", "org.mate.background"),
        ("xfconf-query", "-c", "xfce4-desktop", "-l"),
        ("xrandr", "--listmonitors"),
        ("xrandr", "--current"),
    }

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.env = {
            "HOME": str(self.root / "home"),
            "XDG_DATA_HOME": str(self.root / "data"),
            "XDG_CONFIG_HOME": str(self.root / "config"),
            "XDG_STATE_HOME": str(self.root / "state"),
            "XDG_CACHE_HOME": str(self.root / "cache"),
            "PATH": "/usr/bin",
        }
        for key in ("XDG_DATA_HOME", "XDG_CONFIG_HOME",
                    "XDG_STATE_HOME", "XDG_CACHE_HOME"):
            Path(self.env[key]).mkdir(parents=True)
        self.config_path = (
            Path(self.env["XDG_CONFIG_HOME"])
            / "coinpaper-lite/config.json")
        self.set_desktop_env("GNOME")
        self.tools = {
            "gsettings": "/usr/bin/gsettings",
            "xfconf-query": "/usr/bin/xfconf-query",
            "xrandr": "/usr/bin/xrandr",
            "pcmanfm-qt": "/usr/bin/pcmanfm-qt",
        }
        self.command_results = {}
        self.command_log = []
        self.resolution = (1920, 1080)

    def set_desktop_env(self, *tokens):
        for key in ("XDG_CURRENT_DESKTOP", "XDG_SESSION_DESKTOP",
                    "DESKTOP_SESSION"):
            self.env.pop(key, None)
        keys = ("XDG_CURRENT_DESKTOP", "XDG_SESSION_DESKTOP",
                "DESKTOP_SESSION")
        for key, token in zip(keys, tokens):
            self.env[key] = token

    @staticmethod
    def probe(ok=True, stdout="", stderr="", returncode=0, missing=False,
              timed_out=False, error=None):
        if ok:
            return {
                "ok": True,
                "missing": False,
                "timed_out": False,
                "returncode": 0,
                "stdout": stdout,
                "stderr": stderr,
                "error": None,
            }
        return {
            "ok": False,
            "missing": missing,
            "timed_out": timed_out,
            "returncode": returncode,
            "stdout": stdout,
            "stderr": stderr,
            "error": error or "command failed",
        }

    def set_command(self, command, **kwargs):
        self.command_results[tuple(command)] = self.probe(**kwargs)

    def _fake_tool_path(self, tool, env=None):
        return self.tools.get(tool)

    def _fake_probe_resolution(self, env):
        if self.tools.get("xrandr") is None:
            return None
        return self.resolution

    def _fake_run(self, command, env=None, timeout=20):
        self.command_log.append(tuple(command))
        key = tuple(command)
        if key in self.command_results:
            return dict(self.command_results[key])
        if key[:2] == ("gsettings", "list-keys") and len(key) == 3:
            schema = key[2]
            keys = {
                "org.gnome.desktop.background":
                    "picture-uri picture-uri-dark\n",
                "org.cinnamon.desktop.background": "picture-uri\n",
                "org.mate.background": "picture-filename\n",
            }.get(schema, "")
            return self.probe(ok=True, stdout=keys)
        if key == ("xfconf-query", "-c", "xfce4-desktop", "-l"):
            return self.probe(
                ok=True,
                stdout="/backdrop/screen0/monitor0/workspace0/"
                       "last-image\n")
        if key == ("xrandr", "--listmonitors"):
            return self.probe(
                ok=True,
                stdout="Monitors: 1\n 0: +*HDMI-1 "
                       "1920/344x1080/193+0+0 HDMI-1\n")
        return self.probe(ok=True, stdout="")

    def run_checks(self, **kwargs):
        usage = SimpleNamespace(
            total=10 * 1024 ** 3, used=1024, free=10 * 1024 ** 3)
        with patch.object(
                diagnostics, "probe_python_environment",
                return_value=python_env()), \
                patch.object(
                    diagnostics, "probe_python",
                    return_value=(
                        True, diagnostics.PYSIDE_VERSION, "6.10.0", None)), \
                patch.object(
                    diagnostics, "_tool_path",
                    side_effect=self._fake_tool_path), \
                patch.object(
                    diagnostics, "_run_readonly_command",
                    side_effect=self._fake_run), \
                patch.object(
                    diagnostics, "_probe_resolution",
                    side_effect=self._fake_probe_resolution), \
                patch.object(
                    diagnostics, "_qt_result", return_value=None), \
                patch.object(
                    diagnostics.shutil, "disk_usage",
                    return_value=usage), \
                patch.object(
                    diagnostics, "_filesystem_device",
                    return_value=1), \
                patch.object(
                    diagnostics, "_directory_writable",
                    return_value=True):
            return diagnostics.run_checks(
                self.env, None, system="Linux", machine="x86_64",
                cpu_flags=FULL_FLAGS, **kwargs)

    def assert_read_only_commands(self):
        for command in self.command_log:
            self.assertIn(command, self.ALLOWED_COMMANDS)

    def run_checks_real_tools(self, **kwargs):
        usage = SimpleNamespace(
            total=10 * 1024 ** 3, used=1024, free=10 * 1024 ** 3)
        with patch.object(
                diagnostics, "probe_python_environment",
                return_value=python_env()), \
                patch.object(
                    diagnostics, "probe_python",
                    return_value=(
                        True, diagnostics.PYSIDE_VERSION, "6.10.0", None)), \
                patch.object(
                    diagnostics, "_qt_result", return_value=None), \
                patch.object(
                    diagnostics.shutil, "disk_usage",
                    return_value=usage), \
                patch.object(
                    diagnostics, "_filesystem_device",
                    return_value=1), \
                patch.object(
                    diagnostics, "_directory_writable",
                    return_value=True):
            return diagnostics.run_checks(
                self.env, None, system="Linux", machine="x86_64",
                cpu_flags=FULL_FLAGS, **kwargs)

    def test_gnome_success_and_localized_render(self):
        report = self.run_checks()
        self.assertEqual(report.exit_code, 0)
        self.assert_read_only_commands()
        desktop = by_id(report, "desktop")
        self.assertEqual(desktop.status, "ok")
        self.assertEqual(desktop.severity, "required")
        self.assertEqual(desktop.message_key, "diag.desktop.detected")
        self.assertEqual(desktop.params, {"desktop": "gnome"})
        self.assertEqual(desktop.data["source"], "auto")
        self.assertEqual(desktop.data["desktop_setting"], "auto")
        self.assertEqual(desktop.data["session_desktop"], "gnome")
        self.assertFalse(desktop.data["mandatory_failures"])
        gsettings = by_id(report, "desktop.gsettings")
        self.assertEqual(gsettings.status, "ok")
        self.assertEqual(
            gsettings.message_key, "diag.desktop.gsettings.ok")
        self.assertEqual(
            gsettings.params,
            {"desktop": "gnome",
             "schema": "org.gnome.desktop.background"})
        self.assertEqual(
            set(gsettings.data["keys"]),
            {"picture-uri", "picture-uri-dark"})
        resolution = by_id(report, "desktop.resolution")
        self.assertEqual(resolution.status, "ok")
        self.assertEqual(resolution.severity, "info")
        self.assertEqual(
            resolution.message_key, "diag.desktop.resolution.ok")
        self.assertEqual(
            resolution.params, {"resolution": "1920x1080"})
        self.assertEqual(resolution.data["resolution"], [1920, 1080])
        before = report.to_json()
        english = []
        diagnostics.render_report(
            report, lang="en", output=english.append)
        russian = []
        diagnostics.render_report(
            report, lang="ru", output=russian.append)
        english_text = " ".join(" ".join(english).split())
        russian_text = " ".join(" ".join(russian).split())
        self.assertIn("Desktop GNOME detected", english_text)
        self.assertIn(
            "gsettings and background schema "
            "org.gnome.desktop.background", english_text)
        self.assertIn(
            "Обнаружен рабочий стол GNOME", russian_text)
        self.assertIn(
            "Автоматическое определение разрешения доступно",
            russian_text)
        self.assertEqual(report.to_json(), before)

    def test_cinnamon_and_mate_schema_checks(self):
        self.set_desktop_env("X-Cinnamon")
        report = self.run_checks()
        self.assertEqual(report.exit_code, 0)
        self.assertEqual(
            by_id(report, "desktop").params, {"desktop": "cinnamon"})
        gsettings = by_id(report, "desktop.gsettings")
        self.assertEqual(gsettings.status, "ok")
        self.assertEqual(
            gsettings.params["schema"],
            "org.cinnamon.desktop.background")
        self.assertEqual(gsettings.data["keys"], ["picture-uri"])

        self.set_desktop_env("MATE")
        report = self.run_checks()
        self.assertEqual(report.exit_code, 0)
        self.assertEqual(
            by_id(report, "desktop").params, {"desktop": "mate"})
        gsettings = by_id(report, "desktop.gsettings")
        self.assertEqual(gsettings.status, "ok")
        self.assertEqual(
            gsettings.params["schema"], "org.mate.background")
        self.assertEqual(gsettings.data["keys"], ["picture-filename"])
        self.assert_read_only_commands()

    def test_gsettings_schema_missing_and_required_key_checks(self):
        command = ("gsettings", "list-keys",
                   "org.gnome.desktop.background")
        self.set_command(
            command, ok=False, returncode=1,
            error="gsettings exited with 1: No such schema")
        report = self.run_checks()
        gsettings = by_id(report, "desktop.gsettings")
        self.assertEqual(gsettings.status, "fail")
        self.assertEqual(
            gsettings.message_key, "diag.desktop.schema_missing")
        self.assertEqual(
            gsettings.recommendation_key,
            "diag.desktop.schema_recommendation")
        self.assertEqual(
            gsettings.params,
            {"schema": "org.gnome.desktop.background",
             "desktop": "gnome"})
        self.assertEqual(gsettings.data["error_kind"], "schema_missing")
        desktop = by_id(report, "desktop")
        self.assertEqual(desktop.status, "ok")
        self.assertEqual(desktop.message_key, "diag.desktop.resolved")
        self.assertTrue(desktop.data["mandatory_failures"])
        self.assertEqual(report.exit_code, 1)

        self.command_results.clear()
        self.set_desktop_env("MATE")
        mate_command = ("gsettings", "list-keys",
                        "org.mate.background")
        self.set_command(mate_command, ok=True, stdout="other-key\n")
        report = self.run_checks()
        gsettings = by_id(report, "desktop.gsettings")
        self.assertEqual(gsettings.status, "fail")
        self.assertEqual(
            gsettings.message_key, "diag.desktop.schema_missing")
        self.assertEqual(
            gsettings.data["missing_keys"], ["picture-filename"])
        self.assertEqual(report.exit_code, 1)

        self.command_results.clear()
        self.set_desktop_env("GNOME")
        self.set_command(
            command, ok=True, stdout="picture-uri\n")
        report = self.run_checks()
        gsettings = by_id(report, "desktop.gsettings")
        self.assertEqual(gsettings.status, "ok")
        self.assertEqual(gsettings.data["keys"], ["picture-uri"])
        self.assertEqual(report.exit_code, 0)

    def test_gsettings_tool_missing_and_failure(self):
        self.tools["gsettings"] = None
        report = self.run_checks()
        gsettings = by_id(report, "desktop.gsettings")
        self.assertEqual(gsettings.status, "fail")
        self.assertEqual(
            gsettings.message_key, "diag.desktop.tool_missing")
        self.assertEqual(
            gsettings.recommendation_key,
            "diag.desktop.tool_recommendation")
        self.assertEqual(
            gsettings.params,
            {"tool": "gsettings", "desktop": "gnome"})
        self.assertEqual(gsettings.data["error_kind"], "tool_missing")
        self.assertEqual(report.exit_code, 1)

        self.tools["gsettings"] = "/usr/bin/gsettings"
        self.set_command(
            ("gsettings", "list-keys",
             "org.gnome.desktop.background"),
            ok=False, missing=True, error="gsettings is not installed")
        report = self.run_checks()
        self.assertEqual(
            by_id(report, "desktop.gsettings").message_key,
            "diag.desktop.tool_missing")

        self.command_results.clear()
        self.set_command(
            ("gsettings", "list-keys",
             "org.gnome.desktop.background"),
            ok=False, returncode=None, timed_out=True,
            error="gsettings timed out")
        report = self.run_checks()
        gsettings = by_id(report, "desktop.gsettings")
        self.assertEqual(gsettings.status, "fail")
        self.assertEqual(
            gsettings.message_key, "diag.desktop.tool_failed")
        self.assertEqual(
            gsettings.recommendation_key,
            "diag.desktop.tool_failed.recommendation")
        self.assertEqual(gsettings.data["error_kind"], "tool_failed")
        self.assertEqual(report.exit_code, 1)

    def test_run_readonly_command_handles_invalid_encoding_output(self):
        success = SimpleNamespace(
            returncode=0,
            stdout=b"ok \xff\xfe\n",
            stderr=b"warning \xc3\x28\n",
        )
        with patch.object(
                diagnostics.subprocess, "run",
                return_value=success):
            probe = diagnostics._run_readonly_command(
                ["gsettings", "list-keys", "schema"], self.env)
        self.assertTrue(probe["ok"])
        self.assertIsNone(probe["error"])
        self.assertIn("\ufffd", probe["stdout"])
        self.assertIn("\ufffd", probe["stderr"])
        json.dumps(probe)

        failure = SimpleNamespace(
            returncode=1,
            stdout=b"\xff",
            stderr=b"access \xfe denied\n",
        )
        with patch.object(
                diagnostics.subprocess, "run",
                return_value=failure):
            probe = diagnostics._run_readonly_command(
                ["gsettings", "list-keys", "schema"], self.env)
        self.assertFalse(probe["ok"])
        self.assertEqual(probe["returncode"], 1)
        self.assertIn("\ufffd", probe["error"])
        self.assertIn("\ufffd", probe["stderr"])
        json.dumps(probe)

    def test_gsettings_schema_missing_is_locale_independent(self):
        self.env.pop("LC_ALL", None)
        self.env.pop("LC_MESSAGES", None)
        self.env["LANG"] = "ru_RU.UTF-8"
        self.env["LANGUAGE"] = "ru"
        bindir = self.root / "locale-bin"
        bindir.mkdir()
        script = bindir / "gsettings"
        script.write_text("""#!/bin/sh
if [ "$LC_ALL" = "C" ]; then
    printf 'No such schema "%s"\\n' "$2" >&2
else
    printf 'Схема «%s» не существует\\n' "$2" >&2
fi
exit 1
""")
        script.chmod(0o755)
        self.env["PATH"] = str(bindir)
        self.set_desktop_env("GNOME")
        report = self.run_checks_real_tools()
        gsettings = by_id(report, "desktop.gsettings")
        self.assertEqual(gsettings.status, "fail")
        self.assertEqual(
            gsettings.message_key, "diag.desktop.schema_missing")
        self.assertEqual(gsettings.data["error_kind"], "schema_missing")
        self.assertEqual(gsettings.data["returncode"], 1)
        self.assertEqual(
            by_id(report, "desktop").message_key,
            "diag.desktop.resolved")
        self.assertEqual(report.exit_code, 1)
        self.assertEqual(self.env["LANG"], "ru_RU.UTF-8")
        self.assertEqual(self.env["LANGUAGE"], "ru")
        self.assertNotIn("LC_ALL", self.env)
        self.assertEqual(i18n.resolve_language(env=self.env), "ru")
        russian = []
        diagnostics.render_report(
            report, lang=i18n.resolve_language(env=self.env),
            output=russian.append)
        self.assertTrue(any(
            "Схема фона org.gnome.desktop.background" in line
            and "недоступна" in line
            for line in russian), russian)

        result = SimpleNamespace(
            returncode=0, stdout=b"", stderr=b"")
        with patch.object(
                diagnostics.subprocess, "run",
                return_value=result) as run:
            diagnostics._run_readonly_command(
                ["gsettings", "list-keys", "schema"], self.env)
        command_env = run.call_args.kwargs["env"]
        self.assertEqual(command_env["LC_ALL"], "C")
        self.assertEqual(command_env["LANG"], "ru_RU.UTF-8")
        self.assertNotIn("LC_ALL", self.env)

    def test_gsettings_access_denied_and_crash_are_tool_failures(self):
        command = ("gsettings", "list-keys",
                   "org.gnome.desktop.background")
        self.set_command(
            command, ok=False, returncode=1,
            stderr="Access denied\n",
            error="gsettings exited with 1: Access denied")
        report = self.run_checks()
        gsettings = by_id(report, "desktop.gsettings")
        self.assertEqual(gsettings.status, "fail")
        self.assertEqual(
            gsettings.message_key, "diag.desktop.tool_failed")
        self.assertEqual(
            gsettings.recommendation_key,
            "diag.desktop.tool_failed.recommendation")
        self.assertEqual(gsettings.data["error_kind"], "tool_failed")
        self.assertEqual(gsettings.data["returncode"], 1)
        self.assertEqual(
            by_id(report, "desktop").message_key,
            "diag.desktop.resolved")
        self.assertEqual(report.exit_code, 1)

        self.command_results.clear()
        self.set_command(
            command, ok=False, returncode=-11,
            stderr="",
            error="gsettings exited with -11")
        report = self.run_checks()
        gsettings = by_id(report, "desktop.gsettings")
        self.assertEqual(gsettings.status, "fail")
        self.assertEqual(
            gsettings.message_key, "diag.desktop.tool_failed")
        self.assertEqual(gsettings.data["error_kind"], "tool_failed")
        self.assertEqual(gsettings.data["returncode"], -11)
        self.assertEqual(report.exit_code, 1)

        self.command_results.clear()
        self.set_command(
            command, ok=False, returncode=1,
            stderr='No such schema "org.gnome.desktop.background"\n',
            error='gsettings exited with 1: No such schema '
                  '"org.gnome.desktop.background"')
        report = self.run_checks()
        gsettings = by_id(report, "desktop.gsettings")
        self.assertEqual(gsettings.status, "fail")
        self.assertEqual(
            gsettings.message_key, "diag.desktop.schema_missing")
        self.assertEqual(gsettings.data["error_kind"], "schema_missing")
        self.assertEqual(gsettings.data["returncode"], 1)
        self.assertEqual(report.exit_code, 1)

    def test_xfce_xfconf_missing_and_failure(self):
        self.set_desktop_env("XFCE")
        self.tools["xfconf-query"] = None
        report = self.run_checks()
        xfce = by_id(report, "desktop.xfce")
        self.assertEqual(xfce.status, "fail")
        self.assertEqual(
            xfce.message_key, "diag.desktop.tool_missing")
        self.assertEqual(
            xfce.recommendation_key,
            "diag.desktop.tool_recommendation")
        self.assertEqual(
            xfce.params,
            {"tool": "xfconf-query", "desktop": "xfce"})
        self.assertEqual(xfce.data["error_kind"], "tool_missing")
        self.assertEqual(
            by_id(report, "desktop").message_key,
            "diag.desktop.resolved")
        self.assertEqual(report.exit_code, 1)

        self.tools["xfconf-query"] = "/usr/bin/xfconf-query"
        self.set_command(
            ("xfconf-query", "-c", "xfce4-desktop", "-l"),
            ok=False, returncode=1,
            error="xfconf-query exited with 1: failed")
        report = self.run_checks()
        xfce = by_id(report, "desktop.xfce")
        self.assertEqual(xfce.status, "fail")
        self.assertEqual(
            xfce.message_key, "diag.desktop.tool_failed")
        self.assertEqual(
            xfce.recommendation_key,
            "diag.desktop.tool_failed.recommendation")
        self.assertEqual(xfce.data["error_kind"], "tool_failed")
        self.assertEqual(report.exit_code, 1)

    def test_xfce_existing_properties_fallback_and_ready(self):
        self.set_desktop_env("XFCE")
        self.tools["xrandr"] = None
        report = self.run_checks()
        self.assertEqual(report.exit_code, 0)
        xfce = by_id(report, "desktop.xfce")
        self.assertEqual(xfce.status, "warn")
        self.assertEqual(xfce.severity, "warning")
        self.assertEqual(
            xfce.message_key, "diag.desktop.xfce.xrandr_missing")
        self.assertEqual(
            xfce.recommendation_key,
            "diag.desktop.xfce.xrandr_recommendation")
        self.assertEqual(
            xfce.data["existing_properties"],
            ["/backdrop/screen0/monitor0/workspace0/last-image"])
        self.assertFalse(xfce.data["xrandr_available"])
        self.assertEqual(
            by_id(report, "desktop").message_key,
            "diag.desktop.detected")
        resolution = by_id(report, "desktop.resolution")
        self.assertEqual(resolution.status, "warn")
        self.assertEqual(
            resolution.message_key,
            "diag.desktop.resolution.unavailable")
        self.assertEqual(resolution.data["available"], False)

        self.tools["xrandr"] = "/usr/bin/xrandr"
        self.set_command(
            ("xrandr", "--listmonitors"), ok=True,
            stdout="Monitors: 0\n")
        report = self.run_checks()
        self.assertEqual(report.exit_code, 0)
        xfce = by_id(report, "desktop.xfce")
        self.assertEqual(xfce.status, "ok")
        self.assertEqual(
            xfce.message_key, "diag.desktop.xfce.ready")
        self.assertTrue(xfce.data["xrandr_available"])
        self.assertEqual(xfce.data["monitors"], [])
        self.assertEqual(
            by_id(report, "desktop.resolution").status, "ok")

    def test_xfce_no_properties_targets_missing_and_xrandr_fallback(self):
        self.set_desktop_env("XFCE")
        self.set_command(
            ("xfconf-query", "-c", "xfce4-desktop", "-l"),
            ok=True, stdout="/other/property\n")
        self.tools["xrandr"] = None
        report = self.run_checks()
        xfce = by_id(report, "desktop.xfce")
        self.assertEqual(xfce.status, "fail")
        self.assertEqual(
            xfce.message_key, "diag.desktop.xfce.targets_missing")
        self.assertEqual(
            xfce.recommendation_key,
            "diag.desktop.xfce.targets_recommendation")
        self.assertEqual(xfce.data["existing_properties"], [])
        self.assertEqual(xfce.data["error_kind"], "targets_missing")
        self.assertEqual(
            by_id(report, "desktop").message_key,
            "diag.desktop.resolved")
        self.assertEqual(report.exit_code, 1)

        self.tools["xrandr"] = "/usr/bin/xrandr"
        self.set_command(
            ("xrandr", "--listmonitors"), ok=True,
            stdout="Monitors: 0\n")
        report = self.run_checks()
        xfce = by_id(report, "desktop.xfce")
        self.assertEqual(xfce.status, "fail")
        self.assertEqual(
            xfce.message_key, "diag.desktop.xfce.targets_missing")
        self.assertEqual(report.exit_code, 1)

        self.set_command(
            ("xrandr", "--listmonitors"), ok=True,
            stdout="Monitors: 1\n 0: +*DP-1 "
                   "2560/600x1440/340+0+0 DP-1\n")
        report = self.run_checks()
        xfce = by_id(report, "desktop.xfce")
        self.assertEqual(xfce.status, "ok")
        self.assertEqual(
            xfce.message_key, "diag.desktop.xfce.ready")
        self.assertTrue(xfce.data["targets_from_xrandr"])
        self.assertEqual(xfce.data["monitors"], ["DP-1"])
        self.assertEqual(report.exit_code, 0)

    def test_lxqt_tool_and_session_signals(self):
        self.set_desktop_env("LXQt")
        report = self.run_checks()
        self.assertEqual(report.exit_code, 0)
        self.assertEqual(
            by_id(report, "desktop").params, {"desktop": "lxqt"})
        tool = by_id(report, "desktop.lxqt")
        self.assertEqual(tool.status, "ok")
        self.assertEqual(
            tool.message_key, "diag.desktop.lxqt.tool_ok")
        self.assertTrue(
            tool.data["settings_path"].endswith(
                "pcmanfm-qt/lxqt/settings.conf"))
        session = by_id(report, "desktop.lxqt.session")
        self.assertEqual(session.status, "ok")
        self.assertEqual(
            session.message_key, "diag.desktop.lxqt.session_ok")
        self.assertTrue(session.data["active"])
        self.assertEqual(self.command_log, [])

        self.set_desktop_env("GNOME")
        report = self.run_checks(config={"desktop": "lxqt"})
        self.assertEqual(report.exit_code, 0)
        desktop = by_id(report, "desktop")
        self.assertEqual(desktop.params, {"desktop": "lxqt"})
        self.assertEqual(desktop.data["source"], "config")
        self.assertEqual(desktop.data["desktop_setting"], "lxqt")
        self.assertEqual(desktop.data["session_desktop"], "gnome")
        session = by_id(report, "desktop.lxqt.session")
        self.assertEqual(session.status, "warn")
        self.assertEqual(session.severity, "warning")
        self.assertEqual(
            session.message_key, "diag.desktop.lxqt.session_warning")
        self.assertEqual(
            session.recommendation_key,
            "diag.desktop.lxqt.recommendation")
        self.assertFalse(session.data["active"])

        self.set_desktop_env("LXQt")
        self.tools["pcmanfm-qt"] = None
        report = self.run_checks()
        tool = by_id(report, "desktop.lxqt")
        self.assertEqual(tool.status, "fail")
        self.assertEqual(
            tool.message_key, "diag.desktop.tool_missing")
        self.assertEqual(
            tool.params, {"tool": "pcmanfm-qt", "desktop": "lxqt"})
        self.assertEqual(
            by_id(report, "desktop").message_key,
            "diag.desktop.resolved")
        self.assertEqual(report.exit_code, 1)

    def test_resolution_detection_availability(self):
        self.resolution = None
        report = self.run_checks()
        self.assertEqual(report.exit_code, 0)
        resolution = by_id(report, "desktop.resolution")
        self.assertEqual(resolution.status, "warn")
        self.assertEqual(resolution.severity, "warning")
        self.assertEqual(
            resolution.message_key,
            "diag.desktop.resolution.unavailable")
        self.assertEqual(
            resolution.recommendation_key,
            "diag.desktop.resolution.recommendation")
        self.assertFalse(resolution.data["available"])
        self.assertIsNone(resolution.data["resolution"])

        self.resolution = (2560, 1440)
        report = self.run_checks()
        resolution = by_id(report, "desktop.resolution")
        self.assertEqual(resolution.status, "ok")
        self.assertEqual(resolution.severity, "info")
        self.assertEqual(
            resolution.message_key, "diag.desktop.resolution.ok")
        self.assertEqual(
            resolution.params, {"resolution": "2560x1440"})
        self.assertEqual(
            resolution.data["resolution"], [2560, 1440])
        self.assertEqual(report.exit_code, 0)

    def test_config_file_desktop_override_and_auto_fallback(self):
        self.config_path.parent.mkdir()
        self.config_path.write_text('{"desktop": "xfce"}\n')
        self.set_desktop_env("GNOME")
        report = self.run_checks()
        self.assertEqual(report.exit_code, 0)
        desktop = by_id(report, "desktop")
        self.assertEqual(desktop.params, {"desktop": "xfce"})
        self.assertEqual(desktop.data["source"], "config")
        self.assertEqual(desktop.data["desktop_setting"], "xfce")
        self.assertEqual(desktop.data["session_desktop"], "gnome")
        self.assertEqual(
            by_id(report, "desktop.xfce").status, "ok")

        self.config_path.write_text('{"desktop": "auto"}\n')
        self.set_desktop_env("MATE")
        report = self.run_checks()
        self.assertEqual(report.exit_code, 0)
        desktop = by_id(report, "desktop")
        self.assertEqual(desktop.params, {"desktop": "mate"})
        self.assertEqual(desktop.data["source"], "auto")
        self.assertEqual(desktop.data["desktop_setting"], "auto")
        self.assertEqual(desktop.data["session_desktop"], "mate")
        self.assertEqual(
            by_id(report, "desktop.gsettings").params["schema"],
            "org.mate.background")

    def test_unknown_desktop_fails_and_render_localized(self):
        self.set_desktop_env("KDE")
        report = self.run_checks()
        self.assertEqual(report.exit_code, 1)
        desktop = by_id(report, "desktop")
        self.assertEqual(desktop.status, "fail")
        self.assertEqual(desktop.severity, "required")
        self.assertEqual(desktop.message_key, "diag.desktop.unknown")
        self.assertEqual(
            desktop.recommendation_key, "diag.desktop.recommendation")
        self.assertIn("unsupported desktop: kde", desktop.data["error"])
        self.assertFalse(any(
            result.id in ("desktop.gsettings", "desktop.xfce",
                          "desktop.lxqt", "desktop.resolution")
            for result in report.results))
        before = report.to_json()
        english = []
        diagnostics.render_report(
            report, lang="en", output=english.append)
        russian = []
        diagnostics.render_report(
            report, lang="ru", output=russian.append)
        self.assertTrue(any(
            "Could not determine the desktop" in line
            for line in english), english)
        self.assertTrue(any(
            "Не удалось определить рабочий стол" in line
            for line in russian), russian)
        self.assertEqual(report.to_json(), before)

        self.set_desktop_env()
        report = self.run_checks()
        self.assertEqual(report.exit_code, 1)
        self.assertEqual(
            by_id(report, "desktop").message_key, "diag.desktop.unknown")

    def test_real_tool_probes_use_environment_path(self):
        bindir = self.root / "bin"
        bindir.mkdir()
        scripts = {
            "gsettings": """#!/bin/sh
if [ "$1" = "list-keys" ] && [ "$2" = "org.gnome.desktop.background" ]; then
    printf 'picture-uri picture-uri-dark\\n'
    exit 0
fi
exit 1
""",
            "xfconf-query": """#!/bin/sh
if [ "$1" = "-c" ] && [ "$2" = "xfce4-desktop" ] && [ "$3" = "-l" ]; then
    printf '/backdrop/screen0/monitor0/workspace0/last-image\\n'
    exit 0
fi
exit 1
""",
            "xrandr": """#!/bin/sh
if [ "$1" = "--listmonitors" ]; then
    printf 'Monitors: 1\\n 0: +*HDMI-1 1920/344x1080/193+0+0 HDMI-1\\n'
    exit 0
fi
if [ "$1" = "--current" ]; then
    printf 'Screen 0: current 1920 x 1080\\n'
    printf 'HDMI-1 connected primary 1920x1080+0+0\\n'
    printf '   1920x1080     60.00*+\\n'
    exit 0
fi
exit 1
""",
            "pcmanfm-qt": "#!/bin/sh\nexit 1\n",
        }
        for name, content in scripts.items():
            path = bindir / name
            path.write_text(content)
            path.chmod(0o755)
        self.env["PATH"] = str(bindir)

        self.set_desktop_env("GNOME")
        report = self.run_checks_real_tools()
        self.assertEqual(report.exit_code, 0)
        self.assertEqual(
            by_id(report, "desktop.gsettings").status, "ok")
        resolution = by_id(report, "desktop.resolution")
        self.assertEqual(resolution.status, "ok")
        self.assertEqual(resolution.data["resolution"], [1920, 1080])
        self.assertEqual(
            by_id(report, "desktop.gsettings").data["tool_path"],
            str(bindir / "gsettings"))

        self.set_desktop_env("XFCE")
        report = self.run_checks_real_tools()
        self.assertEqual(report.exit_code, 0)
        xfce = by_id(report, "desktop.xfce")
        self.assertEqual(xfce.status, "ok")
        self.assertEqual(xfce.message_key, "diag.desktop.xfce.ready")
        self.assertEqual(
            xfce.data["existing_properties"],
            ["/backdrop/screen0/monitor0/workspace0/last-image"])
        self.assertEqual(
            by_id(report, "desktop.resolution").status, "ok")

        self.set_desktop_env("LXQt")
        report = self.run_checks_real_tools()
        self.assertEqual(report.exit_code, 0)
        self.assertEqual(
            by_id(report, "desktop.lxqt").status, "ok")
        self.assertEqual(
            by_id(report, "desktop.lxqt.session").status, "ok")

    def test_desktop_checks_do_not_mutate_config_or_commands(self):
        self.config_path.parent.mkdir()
        original = '{"desktop": "xfce"}\n'
        self.config_path.write_text(original)
        self.set_desktop_env("XFCE")
        before = json.loads(self.config_path.read_text())
        report = self.run_checks()
        self.assertEqual(report.exit_code, 0)
        self.assertEqual(self.config_path.read_text(), original)
        self.assertEqual(json.loads(self.config_path.read_text()), before)
        self.assert_read_only_commands()
        for command in self.command_log:
            self.assertNotIn("--set-wallpaper", command)
            self.assertNotIn("-s", command)
            self.assertNotIn("-r", command)
            self.assertNotIn("--create", command)
            self.assertNotIn("set", command)


class EnvironmentDiagnosticsTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.bindir = Path(self.root / "home/.local/bin")
        self.env = {
            "HOME": str(self.root / "home"),
            "XDG_DATA_HOME": str(self.root / "data"),
            "XDG_CONFIG_HOME": str(self.root / "config"),
            "XDG_STATE_HOME": str(self.root / "state"),
            "XDG_CACHE_HOME": str(self.root / "cache"),
            "PATH": str(self.bindir) + os.pathsep + "/usr/bin",
        }
        for key in ("XDG_DATA_HOME", "XDG_CONFIG_HOME",
                    "XDG_STATE_HOME", "XDG_CACHE_HOME"):
            Path(self.env[key]).mkdir(parents=True)
        self.config_path = (
            Path(self.env["XDG_CONFIG_HOME"])
            / "coinpaper-lite/config.json")
        self.tools = {
            "systemctl": "/usr/bin/systemctl",
        }
        self.command_results = {}
        self.command_log = []
        self.systemctl_probe = self.probe(
            ok=True, stdout="active\n", returncode=0)

    @staticmethod
    def probe(ok=True, stdout="", stderr="", returncode=0, missing=False,
              timed_out=False, error=None):
        if ok:
            return {
                "ok": True,
                "missing": False,
                "timed_out": False,
                "returncode": 0,
                "stdout": stdout,
                "stderr": stderr,
                "error": None,
            }
        return {
            "ok": False,
            "missing": missing,
            "timed_out": timed_out,
            "returncode": returncode,
            "stdout": stdout,
            "stderr": stderr,
            "error": error or "command failed",
        }

    def valid_config(self, **overrides):
        data = dict(DEFAULTS)
        data.update(overrides)
        return data

    def write_config(self, content):
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        if not isinstance(content, str):
            content = json.dumps(content)
        self.config_path.write_text(content)
        return content

    def set_systemctl_probe(self, **kwargs):
        self.systemctl_probe = self.probe(**kwargs)

    def _fake_tool_path(self, tool, env=None):
        return self.tools.get(tool)

    def _fake_run(self, command, env=None, timeout=20):
        self.command_log.append(tuple(command))
        key = tuple(command)
        if key in self.command_results:
            return dict(self.command_results[key])
        if key == ("systemctl", "--user", "is-active",
                   "coinpaper-lite.timer"):
            return dict(self.systemctl_probe)
        return self.probe(ok=True)

    def run_checks(self, **kwargs):
        usage = SimpleNamespace(
            total=10 * 1024 ** 3, used=1024, free=10 * 1024 ** 3)
        with patch.object(
                diagnostics, "probe_python_environment",
                return_value=python_env()), \
                patch.object(
                    diagnostics, "probe_python",
                    return_value=(
                        True, diagnostics.PYSIDE_VERSION, "6.10.0", None)), \
                patch.object(
                    diagnostics, "_desktop_results", return_value=[]), \
                patch.object(
                    diagnostics, "_qt_result", return_value=None), \
                patch.object(
                    diagnostics, "_tool_path",
                    side_effect=self._fake_tool_path), \
                patch.object(
                    diagnostics, "_run_readonly_command",
                    side_effect=self._fake_run), \
                patch.object(
                    diagnostics.shutil, "disk_usage",
                    return_value=usage), \
                patch.object(
                    diagnostics, "_filesystem_device",
                    return_value=1), \
                patch.object(
                    diagnostics, "_directory_writable",
                    return_value=True):
            return diagnostics.run_checks(
                self.env, None, system="Linux", machine="x86_64",
                cpu_flags=FULL_FLAGS, **kwargs)

    def assert_only_readonly_systemctl(self):
        for command in self.command_log:
            self.assertEqual(
                command,
                ("systemctl", "--user", "is-active",
                 "coinpaper-lite.timer"))

    def test_absent_config_is_allowed(self):
        report = self.run_checks()
        self.assertEqual(report.exit_code, 0)
        config = by_id(report, "config")
        self.assertEqual(config.status, "ok")
        self.assertEqual(config.severity, "info")
        self.assertEqual(config.message_key, "diag.config.absent")
        self.assertIsNone(config.recommendation_key)
        self.assertFalse(config.data["exists"])
        self.assertIsNone(config.data["valid"])
        self.assertEqual(config.data["path"], str(self.config_path))
        self.assertEqual(report.counts()["fail"], 0)
        self.assertEqual(report.counts()["warn"], 0)
        self.assert_only_readonly_systemctl()
        before = report.to_json()
        english = []
        diagnostics.render_report(
            report, lang="en", output=english.append)
        russian = []
        diagnostics.render_report(
            report, lang="ru", output=russian.append)
        self.assertTrue(any(
            "No configuration file yet" in line
            for line in english), english)
        self.assertTrue(any(
            "Файла конфигурации ещё нет" in line
            for line in russian), russian)
        self.assertEqual(report.to_json(), before)

    def test_valid_config_is_diagnosed_read_only(self):
        self.write_config(self.valid_config(scene="Zen"))
        original = self.config_path.read_bytes()
        report = self.run_checks()
        self.assertEqual(report.exit_code, 0)
        config = by_id(report, "config")
        self.assertEqual(config.status, "ok")
        self.assertEqual(config.severity, "required")
        self.assertEqual(config.message_key, "diag.config.ok")
        self.assertEqual(config.params, {"path": str(self.config_path)})
        self.assertTrue(config.data["exists"])
        self.assertTrue(config.data["valid"])
        self.assertIsNone(config.data["error"])
        self.assertEqual(self.config_path.read_bytes(), original)
        self.assert_only_readonly_systemctl()

    def test_invalid_config_fails_explicitly_and_localized(self):
        cases = (
            ("not json", "not valid JSON"),
            ({"scene": "Aurora", "unknown_option": 1}, "unknown"),
            ({"scene": "MissingScene"}, "invalid scene"),
        )
        for content, expected_error in cases:
            with self.subTest(content=content):
                self.write_config(content)
                report = self.run_checks()
                self.assertEqual(report.exit_code, 1)
                config = by_id(report, "config")
                self.assertEqual(config.status, "fail")
                self.assertEqual(config.severity, "required")
                self.assertEqual(
                    config.message_key, "diag.config.invalid")
                self.assertEqual(
                    config.recommendation_key,
                    "diag.config.recommendation")
                self.assertEqual(
                    config.params["path"], str(self.config_path))
                self.assertIn(expected_error, config.params["error"])
                self.assertFalse(config.data["valid"])
                self.assertTrue(config.data["exists"])
                self.assertEqual(config.recommendation_key,
                                 "diag.config.recommendation")
                before = report.to_json()
                english = []
                diagnostics.render_report(
                    report, lang="en", output=english.append)
                russian = []
                diagnostics.render_report(
                    report, lang="ru", output=russian.append)
                english_text = " ".join(" ".join(english).split())
                russian_text = " ".join(" ".join(russian).split())
                self.assertIn("is invalid.", english_text)
                self.assertIn("некорректна.", russian_text)
                self.assertIn("Details:", english_text)
                self.assertIn("Подробности:", russian_text)
                self.assertIn(expected_error, english_text)
                self.assertEqual(report.to_json(), before)

    def test_config_directory_symlink_is_invalid(self):
        real = self.root / "real-config"
        real.mkdir()
        config_dir = (
            Path(self.env["XDG_CONFIG_HOME"]) / "coinpaper-lite")
        config_dir.symlink_to(real)
        self.config_path = config_dir / "config.json"
        (real / "config.json").write_text(
            json.dumps(self.valid_config()))
        report = self.run_checks()
        self.assertEqual(report.exit_code, 1)
        config = by_id(report, "config")
        self.assertEqual(config.status, "fail")
        self.assertEqual(
            config.message_key, "diag.config.invalid")
        self.assertIn("symlinked configuration",
                      config.params["error"])

    def test_systemctl_missing_or_unreachable_warns(self):
        self.tools["systemctl"] = None
        report = self.run_checks()
        self.assertEqual(report.exit_code, 0)
        systemd = by_id(report, "systemd")
        self.assertEqual(systemd.status, "warn")
        self.assertEqual(systemd.severity, "warning")
        self.assertEqual(
            systemd.message_key, "diag.systemd.unavailable")
        self.assertEqual(
            systemd.recommendation_key,
            "diag.systemd.recommendation")
        self.assertFalse(systemd.data["available"])
        timer = by_id(report, "systemd.timer")
        self.assertEqual(timer.status, "skip")
        self.assertEqual(timer.severity, "info")
        self.assertEqual(
            timer.message_key, "diag.systemd.timer_skipped")
        self.assertFalse(timer.data["checked"])
        self.assertIsNone(timer.data["active"])
        self.assertEqual(report.counts()["warn"], 1)
        self.assertEqual(report.counts()["skip"], 2)
        self.assertEqual(self.command_log, [])

        self.tools["systemctl"] = "/usr/bin/systemctl"
        self.set_systemctl_probe(
            ok=False, returncode=1, stdout="", stderr="",
            error="systemctl --user is-active coinpaper-lite.timer: "
                  "Failed to connect to user scope bus")
        report = self.run_checks()
        systemd = by_id(report, "systemd")
        self.assertEqual(systemd.status, "warn")
        self.assertEqual(
            systemd.message_key, "diag.systemd.unavailable")
        self.assertEqual(systemd.data["returncode"], 1)
        self.assertFalse(systemd.data["available"])
        self.assertEqual(
            by_id(report, "systemd.timer").status, "skip")
        self.assertEqual(report.exit_code, 0)
        self.assert_only_readonly_systemctl()

        self.set_systemctl_probe(
            ok=False, returncode=None, timed_out=True,
            error="systemctl timed out")
        report = self.run_checks()
        self.assertEqual(
            by_id(report, "systemd").message_key,
            "diag.systemd.unavailable")
        self.assertEqual(
            by_id(report, "systemd.timer").status, "skip")
        english = []
        diagnostics.render_report(
            report, lang="en", output=english.append)
        russian = []
        diagnostics.render_report(
            report, lang="ru", output=russian.append)
        self.assertTrue(any(
            "systemctl --user is unavailable" in line
            for line in english), english)
        self.assertTrue(any(
            "systemctl --user недоступен" in line
            for line in russian), russian)
        self.assertTrue(any(
            "Timer state was not checked" in line
            for line in english), english)
        self.assertTrue(any(
            "Состояние таймера не проверялось" in line
            for line in russian), russian)

    def test_systemd_timer_active_and_inactive_states(self):
        report = self.run_checks()
        self.assertEqual(report.exit_code, 0)
        systemd = by_id(report, "systemd")
        self.assertEqual(systemd.status, "ok")
        self.assertEqual(systemd.severity, "info")
        self.assertEqual(
            systemd.message_key, "diag.systemd.available")
        self.assertTrue(systemd.data["available"])
        timer = by_id(report, "systemd.timer")
        self.assertEqual(timer.status, "ok")
        self.assertEqual(timer.severity, "info")
        self.assertEqual(
            timer.message_key, "diag.systemd.timer_active")
        self.assertTrue(timer.data["checked"])
        self.assertTrue(timer.data["active"])
        self.assertEqual(timer.data["state"], "active")
        self.assertEqual(report.counts()["warn"], 0)
        self.assert_only_readonly_systemctl()

        for state in ("inactive", "failed"):
            with self.subTest(state=state):
                self.set_systemctl_probe(
                    ok=False, returncode=3, stdout=state + "\n",
                    stderr="",
                    error="systemctl --user is-active "
                          "coinpaper-lite.timer: " + state)
                report = self.run_checks()
                self.assertEqual(report.exit_code, 0)
                self.assertEqual(
                    by_id(report, "systemd").status, "ok")
                timer = by_id(report, "systemd.timer")
                self.assertEqual(timer.status, "warn")
                self.assertEqual(timer.severity, "warning")
                self.assertEqual(
                    timer.message_key,
                    "diag.systemd.timer_inactive")
                self.assertEqual(
                    timer.recommendation_key,
                    "diag.systemd.recommendation")
                self.assertFalse(timer.data["active"])
                self.assertEqual(timer.data["state"], state)
                self.assertEqual(timer.data["returncode"], 3)
                self.assertEqual(
                    timer.data["timer_unit"],
                    str(Path(self.env["XDG_CONFIG_HOME"])
                        / "systemd/user/coinpaper-lite.timer"))
                english = []
                diagnostics.render_report(
                    report, lang="en", output=english.append)
                russian = []
                diagnostics.render_report(
                    report, lang="ru", output=russian.append)
                self.assertTrue(any(
                    "coinpaper-lite.timer is not active" in line
                    for line in english), english)
                self.assertTrue(any(
                    "coinpaper-lite.timer не активен" in line
                    for line in russian), russian)
                self.assertEqual(report.counts()["fail"], 0)
                self.assert_only_readonly_systemctl()

    def test_path_presence_and_missing_bindir_warning(self):
        report = self.run_checks()
        path = by_id(report, "path")
        self.assertEqual(path.status, "ok")
        self.assertEqual(path.severity, "info")
        self.assertEqual(path.message_key, "diag.path.ok")
        self.assertTrue(path.data["in_path"])
        self.assertEqual(path.params, {"bindir": str(self.bindir)})
        self.assertEqual(report.exit_code, 0)

        self.env["PATH"] = str(self.bindir).rstrip("/") + "/:/usr/bin"
        report = self.run_checks()
        path = by_id(report, "path")
        self.assertEqual(path.status, "ok")
        self.assertEqual(path.message_key, "diag.path.ok")
        self.assertTrue(path.data["in_path"])
        self.assertEqual(path.params, {"bindir": str(self.bindir)})
        self.assertEqual(report.exit_code, 0)

        self.env["PATH"] = "/usr/bin" + os.pathsep + str(self.bindir) + "/./"
        report = self.run_checks()
        path = by_id(report, "path")
        self.assertEqual(path.status, "ok")
        self.assertTrue(path.data["in_path"])

        self.env["PATH"] = "/usr/bin:/bin"
        report = self.run_checks()
        self.assertEqual(report.exit_code, 0)
        path = by_id(report, "path")
        self.assertEqual(path.status, "warn")
        self.assertEqual(path.severity, "warning")
        self.assertEqual(path.message_key, "diag.path.warning")
        self.assertEqual(
            path.recommendation_key, "diag.path.recommendation")
        self.assertEqual(
            path.params,
            {"bindir": str(self.bindir),
             "command": str(self.bindir / "coinpaper-lite")})
        self.assertFalse(path.data["in_path"])
        self.assertEqual(path.data["path_env"], "/usr/bin:/bin")
        self.assertEqual(report.counts()["warn"], 1)
        self.assertEqual(report.counts()["fail"], 0)
        before = report.to_json()
        english = []
        diagnostics.render_report(
            report, lang="en", output=english.append)
        russian = []
        diagnostics.render_report(
            report, lang="ru", output=russian.append)
        self.assertTrue(any(
            str(self.bindir) + " is not in PATH" in line
            for line in english), english)
        self.assertTrue(any(
            str(self.bindir) + " отсутствует в PATH" in line
            for line in russian), russian)
        self.assertEqual(report.to_json(), before)

    def test_systemctl_unknown_unit_is_not_bus_unavailable(self):
        self.set_systemctl_probe(
            ok=False, returncode=4, stdout="unknown\n", stderr="",
            error="systemctl --user is-active coinpaper-lite.timer: "
                  "unknown")
        report = self.run_checks()
        self.assertEqual(report.exit_code, 0)
        systemd = by_id(report, "systemd")
        self.assertEqual(systemd.status, "ok")
        self.assertEqual(systemd.severity, "info")
        self.assertEqual(
            systemd.message_key, "diag.systemd.available")
        self.assertTrue(systemd.data["available"])
        self.assertEqual(systemd.data["returncode"], 4)
        self.assertIsNone(systemd.data["error"])
        timer = by_id(report, "systemd.timer")
        self.assertEqual(timer.status, "warn")
        self.assertEqual(timer.severity, "warning")
        self.assertEqual(
            timer.message_key, "diag.systemd.timer_inactive")
        self.assertEqual(
            timer.recommendation_key, "diag.systemd.recommendation")
        self.assertTrue(timer.data["checked"])
        self.assertFalse(timer.data["active"])
        self.assertEqual(timer.data["state"], "unknown")
        self.assertEqual(timer.data["returncode"], 4)
        self.assertEqual(report.counts()["fail"], 0)
        self.assert_only_readonly_systemctl()

    def test_environment_checks_are_read_only_and_json_is_stable(self):
        self.env["PATH"] = "/usr/bin:/bin"
        self.tools["systemctl"] = None
        self.write_config(self.valid_config())
        original = self.config_path.read_bytes()

        def snapshot():
            entries = []
            for path in [self.root] + sorted(self.root.rglob("*")):
                try:
                    info = path.lstat()
                except OSError:
                    continue
                entries.append((
                    str(path.relative_to(self.root)),
                    stat.S_IMODE(info.st_mode),
                    info.st_size if path.is_file() else None,
                ))
            return entries

        before = snapshot()
        report = self.run_checks()
        after = snapshot()
        self.assertEqual(before, after)
        self.assertEqual(self.config_path.read_bytes(), original)
        self.assert_only_readonly_systemctl()
        self.assertEqual(self.command_log, [])
        config = by_id(report, "config")
        self.assertEqual(config.status, "ok")
        self.assertEqual(config.message_key, "diag.config.ok")
        self.assertEqual(by_id(report, "systemd").status, "warn")
        self.assertEqual(by_id(report, "systemd.timer").status, "skip")
        self.assertEqual(by_id(report, "path").status, "warn")
        self.assertEqual(report.exit_code, 0)
        json_text = report.to_json()
        json.loads(json_text)
        self.assertNotIn("системой", json_text)
        self.assertNotIn("systemctl --user недоступен", json_text)


class QtProbeDiagnosticsTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.env = {
            "HOME": str(self.root / "home"),
            "XDG_DATA_HOME": str(self.root / "data"),
            "XDG_CONFIG_HOME": str(self.root / "config"),
            "XDG_STATE_HOME": str(self.root / "state"),
            "XDG_CACHE_HOME": str(self.root / "cache"),
            "PATH": "/usr/bin",
        }
        for key in ("XDG_DATA_HOME", "XDG_CONFIG_HOME",
                    "XDG_STATE_HOME", "XDG_CACHE_HOME"):
            Path(self.env[key]).mkdir(parents=True)
        self.default_venv = (
            Path(self.env["XDG_DATA_HOME"]) / "coinpaper-lite-venv")
        self.default_env = python_env()
        self.default_pyside = (
            True, diagnostics.PYSIDE_VERSION, "6.12.1", None)
        self.env_by_python = {
            self.key(sys.executable): self.default_env,
        }
        self.pyside_by_python = {
            self.key(sys.executable): self.default_pyside,
        }
        self.probe_results = []
        self.probe_proc = self.qt_success()

    @staticmethod
    def key(python):
        return os.path.abspath(str(python))

    def set_pyside(self, python, *, ok=True,
                   version=diagnostics.PYSIDE_VERSION, error=None):
        if ok and version is None:
            version = diagnostics.PYSIDE_VERSION
        self.pyside_by_python[self.key(python)] = (
            bool(ok),
            version if ok else None,
            "6.12.1" if ok else None,
            error,
        )

    def make_venv(self, path=None, *, state="complete", tainted=False):
        path = self.default_venv if path is None else Path(path)
        path.mkdir(parents=True, exist_ok=True)
        bin_dir = path / "bin"
        bin_dir.mkdir(exist_ok=True)
        (bin_dir / "python3").write_text("#!/bin/sh\n")
        (path / diagnostics.VENV_MARKER).write_text(json.dumps({
            "managed_by": "coinpaper-lite",
            "pyside6": diagnostics.PYSIDE_VERSION,
            "state": state,
            "tainted": tainted,
        }) + "\n")
        return path

    @staticmethod
    def qt_success(pyside="6.12.1", qt="6.12.1",
                   width=64, height=64, graphics_api="OpenGL",
                   graphics_key="graphics_api"):
        data = {
            "pyside_version": pyside,
            "qt_version": qt,
            "width": width,
            "height": height,
        }
        if graphics_api is not None:
            data[graphics_key] = graphics_api
        payload = json.dumps(data).encode() + b"\n"
        return subprocess.CompletedProcess(
            ["python"], 0, stdout=payload, stderr=b"")

    def _probe_env(self, python, env=None):
        return self.env_by_python.get(
            self.key(python), self.default_env)

    def _probe_py(self, python, env):
        return self.pyside_by_python.get(
            self.key(python), self.default_pyside)

    def _fake_subprocess_run(self, command, **kwargs):
        self.probe_results.append((list(command), dict(kwargs)))
        if isinstance(self.probe_proc, BaseException):
            raise self.probe_proc
        return self.probe_proc

    def run_checks(self, **kwargs):
        usage = SimpleNamespace(
            total=10 * 1024 ** 3, used=1024, free=10 * 1024 ** 3)
        with patch.object(
                diagnostics, "probe_python_environment",
                side_effect=self._probe_env), \
                patch.object(
                    diagnostics, "probe_python",
                    side_effect=self._probe_py), \
                patch.object(
                    diagnostics, "_desktop_results", return_value=[]), \
                patch.object(
                    diagnostics, "_environment_results", return_value=[]), \
                patch.object(
                    diagnostics.subprocess, "run",
                    side_effect=self._fake_subprocess_run), \
                patch.object(
                    diagnostics.shutil, "disk_usage",
                    return_value=usage), \
                patch.object(
                    diagnostics, "_filesystem_device",
                    return_value=1), \
                patch.object(
                    diagnostics, "_directory_writable",
                    return_value=True):
            return diagnostics.run_checks(
                self.env, None, system="Linux", machine="x86_64",
                cpu_flags=FULL_FLAGS, **kwargs)

    def run_checks_real_probe(self, **kwargs):
        usage = SimpleNamespace(
            total=10 * 1024 ** 3, used=1024, free=10 * 1024 ** 3)
        with patch.object(
                diagnostics, "probe_python_environment",
                side_effect=self._probe_env), \
                patch.object(
                    diagnostics, "probe_python",
                    side_effect=self._probe_py), \
                patch.object(
                    diagnostics, "_desktop_results", return_value=[]), \
                patch.object(
                    diagnostics, "_environment_results", return_value=[]), \
                patch.object(
                    diagnostics.shutil, "disk_usage",
                    return_value=usage), \
                patch.object(
                    diagnostics, "_filesystem_device",
                    return_value=1), \
                patch.object(
                    diagnostics, "_directory_writable",
                    return_value=True):
            return diagnostics.run_checks(
                self.env, None, system="Linux", machine="x86_64",
                cpu_flags=FULL_FLAGS, **kwargs)

    def test_probe_env_matches_render_backend_and_preserves_override(self):
        default_env = diagnostics._qt_probe_env({
            "HOME": str(self.root / "home"),
        })
        self.assertEqual(default_env["QT_QPA_PLATFORM"], "offscreen")
        self.assertEqual(default_env["QT_SCALE_FACTOR"], "1")
        self.assertEqual(default_env["QT_QUICK_BACKEND"], "rhi")
        self.assertEqual(default_env["QSG_RHI_BACKEND"], "opengl")
        self.assertEqual(default_env["QSG_RENDER_LOOP"], "basic")
        override = {
            "HOME": str(self.root / "home"),
            "QT_QUICK_BACKEND": "software",
        }
        overridden = diagnostics._qt_probe_env(override)
        self.assertEqual(overridden["QT_QUICK_BACKEND"], "software")
        self.assertEqual(override["QT_QUICK_BACKEND"], "software")

    def test_system_python_exact_runs_offscreen_probe(self):
        self.env["QT_QPA_PLATFORM"] = "xcb"
        report = self.run_checks()
        self.assertEqual(report.exit_code, 0)
        self.assertEqual(len(self.probe_results), 1)
        command, options = self.probe_results[0]
        self.assertEqual(command[0], sys.executable)
        self.assertEqual(command[1:3], ["-B", "-c"])
        self.assertEqual(command[3], diagnostics.QT_PROBE_SCRIPT)
        self.assertTrue(options["capture_output"])
        self.assertIs(options["text"], False)
        self.assertEqual(
            options["timeout"], diagnostics.QT_PROBE_TIMEOUT)
        probe_env = options["env"]
        self.assertEqual(probe_env["QT_QPA_PLATFORM"], "offscreen")
        self.assertEqual(probe_env["QT_SCALE_FACTOR"], "1")
        self.assertEqual(probe_env["QT_QUICK_BACKEND"], "rhi")
        self.assertEqual(probe_env["QSG_RHI_BACKEND"], "opengl")
        self.assertEqual(probe_env["QSG_RENDER_LOOP"], "basic")
        self.assertEqual(probe_env["QML_DISABLE_DISK_CACHE"], "1")
        self.assertEqual(probe_env["MESA_SHADER_CACHE_DISABLE"], "1")
        self.assertEqual(probe_env["FONTCONFIG_PATH"], "/dev/null")
        self.assertEqual(probe_env["HOME"], "/proc")
        self.assertEqual(probe_env["XDG_CACHE_HOME"], "/proc")
        self.assertEqual(
            probe_env["PYTHONUSERBASE"],
            str(self.root / "home/.local"))
        self.assertEqual(probe_env["LC_ALL"], "C")
        self.assertEqual(self.env["QT_QPA_PLATFORM"], "xcb")
        self.assertEqual(self.env["HOME"], str(self.root / "home"))
        self.assertEqual(
            self.env["XDG_CACHE_HOME"], str(self.root / "cache"))
        self.assertNotIn("QML_DISABLE_DISK_CACHE", self.env)

        qt = by_id(report, "qt")
        self.assertEqual(qt.status, "ok")
        self.assertEqual(qt.severity, "required")
        self.assertEqual(qt.message_key, "diag.qt.ok")
        self.assertEqual(
            qt.params,
            {"qt_version": "6.12.1", "pyside_version": "6.12.1",
             "graphics_api": "OpenGL"})
        self.assertEqual(qt.data["interpreter"], sys.executable)
        self.assertTrue(qt.data["offscreen"])
        self.assertEqual(qt.data["graphics_api"], "OpenGL")
        self.assertEqual(qt.data["width"], 64)
        self.assertEqual(qt.data["height"], 64)
        before = report.to_json()
        english = []
        diagnostics.render_report(
            report, lang="en", output=english.append)
        russian = []
        diagnostics.render_report(
            report, lang="ru", output=russian.append)
        english_text = " ".join(" ".join(english).split())
        russian_text = " ".join(" ".join(russian).split())
        self.assertIn(
            "rendered an offscreen probe successfully", english_text)
        self.assertIn("проба вне экрана прошла успешно", russian_text)
        self.assertEqual(report.to_json(), before)

    def test_software_and_non_opengl_graphics_api_rejected(self):
        for api_name in ("Software", "Null"):
            with self.subTest(api_name=api_name):
                self.probe_proc = self.qt_success(graphics_api=api_name)
                report = self.run_checks()
                self.assertEqual(report.exit_code, 1)
                qt = by_id(report, "qt")
                self.assertEqual(qt.status, "fail")
                self.assertEqual(
                    qt.message_key, "diag.qt.probe_failed")
                self.assertEqual(
                    qt.recommendation_key,
                    "diag.qt.probe_recommendation")
                self.assertEqual(qt.params["graphics_api"], api_name)
                self.assertEqual(qt.data["graphics_api"], api_name)
                self.assertIn("is not OpenGL", qt.params["detail"])
                self.assertFalse(qt.data["timeout"])
        self.probe_proc = self.qt_success(
            graphics_api="OpenGL", graphics_key="graphicsApi")
        report = self.run_checks()
        self.assertEqual(report.exit_code, 0)
        self.assertEqual(
            by_id(report, "qt").data["graphics_api"], "OpenGL")
        self.probe_proc = self.qt_success(graphics_api=None)
        report = self.run_checks()
        self.assertEqual(report.exit_code, 1)
        self.assertIn(
            "missing graphics_api",
            by_id(report, "qt").params["detail"])

    def test_selected_managed_venv_python_runs_probe(self):
        venv = self.make_venv()
        venv_python = venv / "bin/python3"
        self.env_by_python[self.key(venv_python)] = python_env(
            version=(3, 13, 1))
        self.set_pyside(sys.executable, ok=False, version=None,
                        error="no system PySide6")
        self.set_pyside(venv_python)
        report = self.run_checks()
        self.assertEqual(report.exit_code, 0)
        self.assertEqual(
            by_id(report, "pyside6").message_key,
            "diag.pyside6.venv.ready")
        self.assertEqual(len(self.probe_results), 1)
        self.assertEqual(
            self.probe_results[0][0][0], str(venv_python))
        qt = by_id(report, "qt")
        self.assertEqual(qt.status, "ok")
        self.assertEqual(qt.data["interpreter"], str(venv_python))
        self.assertEqual(qt.data["mode"], "default")

    def test_explicit_python_mismatch_probes_and_missing_pyside_skips(self):
        candidate = str(self.root / "custom/bin/python3")
        self.env_by_python[self.key(candidate)] = python_env(
            version=(3, 12, 2))
        self.set_pyside(candidate, version="6.11.0")
        self.probe_proc = self.qt_success(pyside="6.11.0")
        report = self.run_checks(python=candidate)
        self.assertEqual(report.exit_code, 0)
        self.assertEqual(
            by_id(report, "pyside6").message_key,
            "diag.pyside6.mismatch.python")
        self.assertEqual(
            self.probe_results[0][0][0], candidate)
        qt = by_id(report, "qt")
        self.assertEqual(qt.status, "ok")
        self.assertEqual(
            qt.params["pyside_version"], "6.11.0")

        self.probe_results.clear()
        self.probe_proc = AssertionError(
            "Qt probe must not run without PySide6")
        self.set_pyside(
            candidate, ok=False, version=None, error="No module named PySide6")
        report = self.run_checks(python=candidate)
        self.assertEqual(report.exit_code, 1)
        self.assertEqual(
            by_id(report, "pyside6").message_key,
            "diag.pyside6.missing.python")
        self.assertEqual(self.probe_results, [])
        qt = by_id(report, "qt")
        self.assertEqual(qt.status, "skip")
        self.assertEqual(qt.severity, "info")
        self.assertEqual(qt.message_key, "diag.qt.skipped")
        self.assertEqual(
            qt.params, {"required": diagnostics.PYSIDE_VERSION})
        self.assertEqual(
            qt.data["pyside_message_key"],
            "diag.pyside6.missing.python")

    def test_qt_skipped_when_setup_required(self):
        self.set_pyside(sys.executable, ok=False, version=None,
                        error="missing")
        self.probe_proc = AssertionError(
            "Qt probe must not run before venv setup")
        report = self.run_checks()
        self.assertEqual(report.exit_code, 0)
        self.assertEqual(self.probe_results, [])
        self.assertEqual(
            by_id(report, "pyside6").message_key,
            "diag.pyside6.missing.default")
        qt = by_id(report, "qt")
        self.assertEqual(qt.status, "skip")
        self.assertEqual(qt.message_key, "diag.qt.skipped")
        self.assertIsNone(qt.data["interpreter"])

        self.probe_results.clear()
        venv = self.make_venv()
        venv_python = venv / "bin/python3"
        self.env_by_python[self.key(venv_python)] = python_env(
            version=(3, 13, 1))
        self.set_pyside(venv_python, version="6.11.0")
        report = self.run_checks(setup_venv_requested=True)
        self.assertEqual(report.exit_code, 0)
        self.assertEqual(self.probe_results, [])
        self.assertEqual(
            by_id(report, "pyside6").message_key,
            "diag.pyside6.venv.needs_setup")
        self.assertEqual(by_id(report, "qt").status, "skip")

    def test_qt_probe_exit_code_and_signal_failures(self):
        self.probe_proc = subprocess.CompletedProcess(
            ["python"], 1, stdout=b"", stderr=b"QML load failed\n")
        report = self.run_checks()
        self.assertEqual(report.exit_code, 1)
        qt = by_id(report, "qt")
        self.assertEqual(qt.status, "fail")
        self.assertEqual(qt.severity, "required")
        self.assertEqual(qt.message_key, "diag.qt.probe_failed")
        self.assertEqual(
            qt.recommendation_key, "diag.qt.probe_recommendation")
        self.assertEqual(qt.params["returncode"], 1)
        self.assertEqual(qt.params["signal"], 0)
        self.assertFalse(qt.params["timeout"])
        self.assertIn("QML load failed", qt.params["detail"])
        self.assertEqual(qt.data["returncode"], 1)
        self.assertEqual(qt.data["signal"], 0)
        self.assertFalse(qt.data["timeout"])
        self.assertEqual(qt.data["interpreter"], sys.executable)
        before = report.to_json()
        english = []
        diagnostics.render_report(
            report, lang="en", output=english.append)
        russian = []
        diagnostics.render_report(
            report, lang="ru", output=russian.append)
        english_text = " ".join(" ".join(english).split())
        russian_text = " ".join(" ".join(russian).split())
        self.assertIn("Qt offscreen probe failed", english_text)
        self.assertIn(
            "Проба Qt вне экрана завершилась с кодом возврата 1",
            russian_text)
        self.assertEqual(report.to_json(), before)

        self.probe_proc = subprocess.CompletedProcess(
            ["python"], -6, stdout=b"", stderr=b"aborted\n")
        report = self.run_checks()
        qt = by_id(report, "qt")
        self.assertEqual(qt.status, "fail")
        self.assertEqual(qt.params["returncode"], 0)
        self.assertEqual(qt.params["signal"], 6)
        self.assertEqual(qt.data["signal"], 6)
        self.assertEqual(qt.data["raw_returncode"], -6)
        self.assertIn("aborted", qt.params["detail"])
        self.assertEqual(report.exit_code, 1)

    def test_qt_probe_timeout_and_invalid_output(self):
        self.probe_proc = subprocess.TimeoutExpired(
            ["python"], diagnostics.QT_PROBE_TIMEOUT)
        report = self.run_checks()
        self.assertEqual(report.exit_code, 1)
        qt = by_id(report, "qt")
        self.assertEqual(qt.status, "fail")
        self.assertEqual(qt.message_key, "diag.qt.probe_failed")
        self.assertTrue(qt.params["timeout"])
        self.assertEqual(qt.params["returncode"], 0)
        self.assertEqual(qt.params["signal"], 0)
        self.assertTrue(qt.data["timeout"])
        self.assertTrue(qt.data["timed_out"])
        self.assertEqual(
            qt.data["timeout_seconds"],
            diagnostics.QT_PROBE_TIMEOUT)
        self.assertIn("timed out", qt.params["detail"])

        self.probe_proc = subprocess.CompletedProcess(
            ["python"], 0, stdout=b"not json\n", stderr=b"")
        report = self.run_checks()
        self.assertEqual(report.exit_code, 1)
        qt = by_id(report, "qt")
        self.assertEqual(qt.status, "fail")
        self.assertEqual(qt.message_key, "diag.qt.probe_failed")
        self.assertIn("invalid probe output", qt.params["detail"])
        self.assertFalse(qt.data["timeout"])

    def test_qt_probe_launch_missing_binary_fails(self):
        self.probe_proc = FileNotFoundError("interpreter vanished")
        report = self.run_checks()
        self.assertEqual(report.exit_code, 1)
        qt = by_id(report, "qt")
        self.assertEqual(qt.status, "fail")
        self.assertEqual(qt.message_key, "diag.qt.probe_failed")
        self.assertIn("is not installed", qt.params["detail"])
        self.assertFalse(qt.data["timeout"])

    def test_real_qt_probe_is_offscreen_and_read_only(self):
        def snapshot():
            entries = []
            for path in [self.root] + sorted(self.root.rglob("*")):
                try:
                    info = path.lstat()
                except OSError:
                    continue
                entries.append((
                    str(path.relative_to(self.root)),
                    stat.S_IMODE(info.st_mode),
                    info.st_size if path.is_file() else None,
                ))
            return entries

        before = snapshot()
        probe = diagnostics._run_qt_probe(sys.executable, self.env)
        if probe["ok"]:
            payload = json.loads(probe["stdout"].strip().splitlines()[-1])
            self.assertEqual(payload["pyside_version"],
                             diagnostics.PYSIDE_VERSION)
            self.assertEqual(payload["qt_version"], "6.12.1")
            self.assertEqual(
                (payload["width"], payload["height"]), (64, 64))
            self.assertIn(
                payload["graphics_api"].rsplit(".", 1)[-1],
                {"OpenGL", "OpenGLES"})
        else:
            self.assertFalse(probe["timed_out"])
            self.assertIsNotNone(probe["returncode"])
            self.assertNotEqual(probe["returncode"], 0)
        self.assertEqual(snapshot(), before)

        self.env["QT_QUICK_BACKEND"] = "software"
        report = self.run_checks_real_probe()
        self.assertEqual(report.exit_code, 1)
        qt = by_id(report, "qt")
        self.assertEqual(qt.status, "fail")
        self.assertEqual(qt.message_key, "diag.qt.probe_failed")
        self.assertEqual(qt.data["graphics_api"], "Software")
        self.assertIn("is not OpenGL", qt.params["detail"])
        self.assertEqual(snapshot(), before)


class DiagnosticsImportTest(unittest.TestCase):
    def test_diagnostics_works_without_sqlite3(self):
        root = Path(__file__).resolve().parents[1]
        script = (
            "import builtins, sys\n"
            "real_import = builtins.__import__\n"
            "def blocked(name, *args, **kwargs):\n"
            "    if name == 'sqlite3' or name.startswith('sqlite3.'):\n"
            "        raise ModuleNotFoundError(\"No module named 'sqlite3'\")\n"
            "    return real_import(name, *args, **kwargs)\n"
            "builtins.__import__ = blocked\n"
            f"sys.path.insert(0, {str(root)!r})\n"
            "from coinpaper_lite import diagnostics\n"
            "info = diagnostics._current_python_environment()\n"
            "assert info['sqlite3'] is False\n"
            "results = diagnostics._python_environment_results(\n"
            "    sys.executable, info)\n"
            "sqlite_results = [r for r in results "
            "if r.id == 'python.sqlite3']\n"
            "assert len(sqlite_results) == 1\n"
            "assert sqlite_results[0].status == 'fail'\n"
            "assert sqlite_results[0].message_key == "
            "'diag.python.sqlite_missing'\n"
            "print('ok')\n"
        )
        result = subprocess.run(
            [sys.executable, "-B", "-c", script],
            capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("ok", result.stdout)


if __name__ == "__main__":
    unittest.main()
