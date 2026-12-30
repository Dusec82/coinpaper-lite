import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from coinpaper_lite import pyside_download


def runtime_info(**overrides):
    data = {
        "version": [3, 12, 7],
        "version_string": "3.12.7",
        "implementation": "cpython",
        "abiflags": "",
        "gil_disabled": False,
        "platform_system": "Linux",
        "platform_machine": "x86_64",
        "sys_platform": "linux",
        "sysconfig_platform": "linux-x86_64",
        "libc_name": "glibc",
        "libc_version": "2.44",
    }
    data.update(overrides)
    return data


class PySideDownloadCompatibilityTest(unittest.TestCase):
    def assess(self, info=None, **kwargs):
        return pyside_download.assess_download(
            runtime_info(**(info or {})), env=kwargs.pop("env", {}), **kwargs)

    def test_x86_64_and_aarch64_glibc_boundaries(self):
        cases = (
            ("linux-x86_64", "2.33", "incompatible", "glibc_too_old"),
            ("linux-x86_64", "2.34", "compatible", "compatible"),
            ("linux-x86_64", "2.44", "compatible", "compatible"),
            ("linux-aarch64", "2.38", "incompatible", "glibc_too_old"),
            ("linux-aarch64", "2.39", "compatible", "compatible"),
            ("linux-aarch64", "2.40", "compatible", "compatible"),
        )
        for platform_tag, glibc, state, reason in cases:
            with self.subTest(platform=platform_tag, glibc=glibc):
                result = self.assess({
                    "sysconfig_platform": platform_tag,
                    "platform_machine": platform_tag.split("-", 1)[1],
                    "libc_version": glibc,
                })
                self.assertEqual(result["state"], state)
                self.assertEqual(result["reason"], reason)
                self.assertEqual(
                    result["message_key"],
                    pyside_download.MESSAGE_KEYS[reason])
                self.assertIsInstance(result["params"], dict)
                self.assertNotIn("", result["params"].values())

    def test_python_and_abi_boundaries(self):
        cases = (
            ({"version": [3, 9, 18], "version_string": "3.9.18"},
             "incompatible", "unsupported_python"),
            ({"version": [3, 10, 0], "version_string": "3.10.0"},
             "compatible", "compatible"),
            ({"version": [3, 15, 9], "version_string": "3.15.9"},
             "compatible", "compatible"),
            ({"version": [3, 16, 0], "version_string": "3.16.0"},
             "incompatible", "unsupported_python"),
            ({"implementation": "pypy"},
             "incompatible", "unsupported_python"),
            ({"implementation": None},
             "unknown", "unknown_python"),
            ({"version": None, "version_string": None},
             "unknown", "unknown_python"),
            ({"gil_disabled": True, "version": [3, 14, 0],
              "version_string": "3.14.0"},
             "incompatible", "unsupported_abi"),
            ({"abiflags": "t", "gil_disabled": False},
             "incompatible", "unsupported_abi"),
            ({"abiflags": None, "gil_disabled": None},
             "unknown", "unknown_abi"),
            ({"abiflags": "d"},
             "compatible", "compatible"),
        )
        for changes, state, reason in cases:
            with self.subTest(changes=changes):
                result = self.assess(changes)
                self.assertEqual(result["state"], state)
                self.assertEqual(result["reason"], reason)

    def test_unknown_libc_and_known_non_glibc_are_distinct(self):
        cases = (
            ({"libc_name": "", "libc_version": ""},
             "unknown", "unknown_libc"),
            ({"libc_name": "unknown", "libc_version": "2.39"},
             "unknown", "unknown_libc"),
            ({"libc_name": "glibc", "libc_version": ""},
             "unknown", "unknown_libc"),
            ({"libc_name": "glibc", "libc_version": "not-a-version"},
             "unknown", "unknown_libc"),
            ({"libc_name": "musl", "libc_version": "1.2.5"},
             "incompatible", "non_glibc"),
            ({"libc_name": "GLIBC", "libc_version": "2.39.0"},
             "compatible", "compatible"),
        )
        for changes, state, reason in cases:
            with self.subTest(changes=changes):
                result = self.assess(changes)
                self.assertEqual(result["state"], state)
                self.assertEqual(result["reason"], reason)
                if reason == "unknown_libc":
                    self.assertEqual(
                        result["recommendation_key"],
                        "diag.pyside6.download.recommendation.unknown")
                if reason == "non_glibc":
                    self.assertEqual(result["data"]["libc_name"], "musl")

    def test_arm64_uses_pip_platform_tag_not_only_cpu_name(self):
        arm64 = self.assess({
            "platform_machine": "arm64",
            "sysconfig_platform": "linux-arm64",
            "libc_version": "2.39",
        })
        self.assertEqual(arm64["state"], "incompatible")
        self.assertEqual(arm64["reason"], "arm64_wheel_tag")
        self.assertEqual(arm64["params"]["platform"], "linux_arm64")

        tag_wins = self.assess({
            "platform_machine": "arm64",
            "sysconfig_platform": "linux-aarch64",
            "libc_version": "2.39",
        })
        self.assertEqual(tag_wins["state"], "compatible")
        self.assertEqual(tag_wins["data"]["platform_tag"], "linux_aarch64")

        tag_arm64_wins = self.assess({
            "platform_machine": "aarch64",
            "sysconfig_platform": "linux-arm64",
            "libc_version": "2.39",
        })
        self.assertEqual(tag_arm64_wins["reason"], "arm64_wheel_tag")

        unknown_tag = self.assess({
            "platform_machine": "arm64",
            "sysconfig_platform": None,
            "libc_version": "2.39",
        })
        self.assertEqual(unknown_tag["state"], "unknown")
        self.assertEqual(unknown_tag["reason"], "unknown_platform")

        other = self.assess({
            "platform_machine": "riscv64",
            "sysconfig_platform": "linux-riscv64",
            "libc_version": "2.39",
        })
        self.assertEqual(other["state"], "incompatible")
        self.assertEqual(other["reason"], "unsupported_platform")

        windows = self.assess({
            "platform_system": "Windows",
            "sys_platform": "win32",
            "sysconfig_platform": "win-amd64",
        })
        self.assertEqual(windows["state"], "incompatible")
        self.assertEqual(windows["reason"], "not_linux")

        no_platform = self.assess({
            "platform_system": None,
            "sys_platform": None,
            "sysconfig_platform": None,
        })
        self.assertEqual(no_platform["state"], "unknown")
        self.assertEqual(no_platform["reason"], "unknown_platform")

    def test_alternative_sources_downgrade_and_never_leak_values(self):
        secret_url = "https://user:secret-token@example.invalid/simple"
        insecure = self.assess(
            {"libc_version": "2.30"},
            env={"PIP_INDEX_URL": secret_url})
        self.assertEqual(insecure["state"], "unknown")
        self.assertEqual(insecure["reason"], "alternative_source")
        self.assertEqual(
            insecure["message_key"],
            "diag.pyside6.download.alternative_source")
        self.assertEqual(
            insecure["recommendation_key"],
            "diag.pyside6.download.recommendation.unknown")
        self.assertEqual(
            insecure["data"]["official_state"], "incompatible")
        self.assertEqual(
            insecure["data"]["official_reason"], "glibc_too_old")
        self.assertTrue(insecure["data"]["alternative_sources"])
        serialized = json.dumps(insecure, ensure_ascii=False)
        for fragment in ("secret-token", "https://", "example.invalid",
                         "user"):
            self.assertNotIn(fragment, serialized)

        for env in (
                {"PIP_EXTRA_INDEX_URL": secret_url},
                {"PIP_FIND_LINKS": "/private/secret-wheels"},
                {"PIP_NO_INDEX": "1"}):
            with self.subTest(env_keys=tuple(env)):
                result = self.assess({"libc_version": "2.30"}, env=env)
                self.assertEqual(result["reason"], "alternative_source")
                self.assertNotIn(
                    "secret-wheels", json.dumps(result, ensure_ascii=False))

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cfg_dir = root / "xdg" / "pip"
            cfg_dir.mkdir(parents=True)
            (cfg_dir / "pip.conf").write_text(
                "[global]\nindex-url = " + secret_url + "\n",
                encoding="utf-8")
            from_config = self.assess(
                {"libc_version": "2.30"},
                env={
                    "HOME": str(root / "home"),
                    "XDG_CONFIG_HOME": str(root / "xdg"),
                })
            self.assertEqual(from_config["reason"], "alternative_source")
            self.assertNotIn(
                "secret-token", json.dumps(from_config, ensure_ascii=False))

            disabled = self.assess(
                {"libc_version": "2.30"},
                env={"PIP_CONFIG_FILE": os.devnull,
                     "HOME": str(root / "home"),
                     "XDG_CONFIG_HOME": str(root / "xdg")})
            self.assertEqual(disabled["state"], "incompatible")
            self.assertEqual(disabled["reason"], "glibc_too_old")

        compatible_alt = self.assess(
            env={"PIP_INDEX_URL": secret_url})
        self.assertEqual(compatible_alt["state"], "compatible")
        self.assertTrue(compatible_alt["data"]["alternative_sources"])
        unknown_alt = self.assess(
            {"libc_name": "", "libc_version": ""},
            env={"PIP_INDEX_URL": secret_url})
        self.assertEqual(unknown_alt["state"], "unknown")
        self.assertEqual(unknown_alt["reason"], "unknown_libc")
        self.assertTrue(unknown_alt["data"]["alternative_sources"])
        self.assertNotIn(
            "secret-token", json.dumps(unknown_alt, ensure_ascii=False))

    def test_current_and_probed_runtime_info(self):
        current = pyside_download.current_runtime_info()
        self.assertEqual(current["implementation"], "cpython")
        self.assertIn(len(current["version"]), (2, 3))
        self.assertIn("sysconfig_platform", current)
        probed = pyside_download.probe_runtime_info(sys.executable, {})
        self.assertTrue(probed["ok"])
        self.assertEqual(probed["implementation"], current["implementation"])
        self.assertEqual(probed["version"], current["version"])
        self.assertEqual(
            probed["sysconfig_platform"], current["sysconfig_platform"])
        broken = pyside_download.probe_runtime_info(
            "/nonexistent/coinpaper-python", {})
        self.assertFalse(broken["ok"])
        assessment = pyside_download.assess_download(
            broken, env={"PIP_INDEX_URL": "https://secret.invalid/simple"})
        self.assertEqual(assessment["state"], "unknown")
        self.assertNotIn("secret", json.dumps(assessment))


if __name__ == "__main__":
    unittest.main()
