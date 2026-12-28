import os
from pathlib import Path
import re
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from coinpaper_lite import i18n


PLACEHOLDER = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")


class LanguageSelectionTest(unittest.TestCase):
    def test_explicit_config_language_wins_over_locale(self):
        self.assertEqual(
            i18n.resolve_language({"language": "ru"}, {"LANG": "en_US.UTF-8"}),
            "ru")
        self.assertEqual(
            i18n.resolve_language({"language": "en"}, {"LANG": "ru_RU.UTF-8"}),
            "en")
        self.assertEqual(
            i18n.resolve_language(
                {"language": "ru"}, {"LC_ALL": "en_US.UTF-8"}),
            "ru")

    def test_auto_and_missing_config_use_environment_locale(self):
        self.assertEqual(
            i18n.resolve_language({"language": "auto"},
                                  {"LANG": "ru_RU.UTF-8"}),
            "ru")
        self.assertEqual(
            i18n.resolve_language(None, {"LANG": "ru_RU.UTF-8"}), "ru")
        self.assertEqual(
            i18n.resolve_language({}, {"LANG": "en_US.UTF-8"}), "en")

    def test_locale_precedence(self):
        self.assertEqual(
            i18n.resolve_language(None, {
                "LC_ALL": "en_US.UTF-8",
                "LC_MESSAGES": "ru_RU.UTF-8",
                "LANG": "ru_RU.UTF-8",
            }),
            "en")
        self.assertEqual(
            i18n.resolve_language(None, {
                "LC_MESSAGES": "ru_RU.UTF-8",
                "LANG": "en_US.UTF-8",
            }),
            "ru")
        self.assertEqual(
            i18n.resolve_language(None, {"LANG": "ru_RU.UTF-8"}), "ru")
        self.assertEqual(
            i18n.resolve_language(None, {
                "LC_ALL": "",
                "LC_MESSAGES": "",
                "LANG": "ru_RU.UTF-8",
            }),
            "ru")

    def test_unknown_locale_and_invalid_config_fall_back_to_english(self):
        self.assertEqual(
            i18n.resolve_language({"language": "de"},
                                  {"LANG": "ru_RU.UTF-8"}),
            "ru")
        self.assertEqual(
            i18n.resolve_language({"language": "auto"}, {"LANG": "de_DE"}),
            "en")
        self.assertEqual(i18n.resolve_language(None, {}), "en")
        self.assertEqual(
            i18n.resolve_language(None, {"LANG": "C.UTF-8"}), "en")

    def test_environment_fallback_when_env_argument_is_missing(self):
        with patch.dict(
                os.environ,
                {"LC_ALL": "", "LC_MESSAGES": "", "LANG": "ru_RU.UTF-8"},
                clear=True):
            self.assertEqual(i18n.resolve_language({"language": "auto"}), "ru")
            self.assertEqual(i18n.resolve_language(), "ru")


class MessageCatalogTest(unittest.TestCase):
    def test_languages_and_keys_are_complete(self):
        self.assertEqual(i18n.SUPPORTED_LANGUAGES, ("en", "ru"))
        self.assertEqual(i18n.DEFAULT_LANGUAGE, "en")
        self.assertEqual(set(i18n.MESSAGES), set(i18n.SUPPORTED_LANGUAGES))
        english = i18n.MESSAGES["en"]
        russian = i18n.MESSAGES["ru"]
        self.assertTrue(english)
        self.assertEqual(set(english), set(russian))
        for key in english:
            self.assertIsInstance(english[key], str, key)
            self.assertIsInstance(russian[key], str, key)
            self.assertTrue(english[key].strip(), key)
            self.assertTrue(russian[key].strip(), key)

    def test_placeholders_match_between_languages(self):
        english = i18n.MESSAGES["en"]
        russian = i18n.MESSAGES["ru"]
        for key in english:
            en_placeholders = PLACEHOLDER.findall(english[key])
            ru_placeholders = PLACEHOLDER.findall(russian[key])
            self.assertEqual(
                set(en_placeholders), set(ru_placeholders), key)
            self.assertEqual(english[key].count("{"), len(en_placeholders), key)
            self.assertEqual(english[key].count("}"), len(en_placeholders), key)
            self.assertEqual(russian[key].count("{"), len(ru_placeholders), key)
            self.assertEqual(russian[key].count("}"), len(ru_placeholders), key)

    def test_diagnostic_catalog_covers_planned_groups(self):
        english = i18n.MESSAGES["en"]
        for prefix in (
                "diag.os.",
                "diag.cpu.",
                "diag.python.",
                "diag.pyside6.",
                "diag.disk.",
                "diag.permissions.",
                "diag.desktop.",
                "diag.desktop.xfce.",
                "diag.qt.",
                "diag.systemd.",
                "diag.path.",
                "diag.config.",
                "diag.backup.",
                "diag.install.",
        ):
            self.assertTrue(
                any(key.startswith(prefix) for key in english), prefix)
        self.assertIn("diag.cpu.unverified", english)
        self.assertIn("diag.desktop.xfce.targets_missing", english)

    def test_english_and_russian_samples(self):
        self.assertEqual(
            i18n.tr("en", "diag.title"),
            "Coinpaper Lite environment check")
        self.assertEqual(
            i18n.tr("ru", "diag.title"),
            "Проверка окружения Coinpaper Lite")
        self.assertRegex(i18n.tr("ru", "diag.cpu.unverified",
                                 arch="aarch64"), r"[А-Яа-я]")
        self.assertEqual(
            i18n.tr("en", "diag.status.unverified"), "UNVERIFIED")
        self.assertEqual(
            i18n.tr("ru", "diag.status.unverified"), "НЕ ПРОВЕРЕНО")

    def test_unknown_language_falls_back_to_english(self):
        self.assertEqual(
            i18n.tr("de", "diag.title"),
            i18n.tr("en", "diag.title"))
        self.assertEqual(
            i18n.tr(None, "diag.status.ok"),
            i18n.tr("en", "diag.status.ok"))

    def test_missing_key_returns_key(self):
        self.assertEqual(
            i18n.tr("en", "diag.no.such.key"), "diag.no.such.key")
        self.assertEqual(
            i18n.tr("ru", "diag.no.such.key"), "diag.no.such.key")

    def test_missing_or_empty_translation_falls_back_to_english(self):
        key = "diag.pyside6.exact"
        values = {"version": "6.12.1", "python": "/usr/bin/python3"}
        expected = i18n.tr("en", key, **values)
        with patch.dict(i18n.MESSAGES["ru"], {}, clear=True):
            self.assertEqual(i18n.tr("ru", key, **values), expected)
        with patch.dict(i18n.MESSAGES["ru"], {key: ""}):
            self.assertEqual(i18n.tr("ru", key, **values), expected)

    def test_substitution_and_missing_parameters_are_safe(self):
        rendered = i18n.tr(
            "en", "diag.pyside6.exact",
            version="6.12.1", python="/opt/venv/bin/python3",
            extra="ignored")
        self.assertEqual(
            rendered,
            "PySide6 6.12.1 is available via /opt/venv/bin/python3.")
        missing = i18n.tr("en", "diag.pyside6.exact", version="6.12.1")
        self.assertEqual(
            missing, "PySide6 6.12.1 is available via {python}.")
        self.assertEqual(
            i18n.format_message("{a} {b} {a}", a="{b}", b="X"),
            "{b} X {b}")
        self.assertEqual(
            i18n.format_message("no placeholders", ignored="x"),
            "no placeholders")
        self.assertEqual(i18n.format_message(None), "")
        repeated = i18n.tr(
            "ru", "diag.backup.desktop_mismatch",
            backup_desktop="xfce", current_desktop="gnome")
        self.assertIn("xfce", repeated)
        self.assertIn("gnome", repeated)
        self.assertNotIn("{backup_desktop}", repeated)
        self.assertNotIn("{current_desktop}", repeated)

    def test_all_catalog_messages_format_with_their_placeholders(self):
        for language in i18n.SUPPORTED_LANGUAGES:
            for key, template in i18n.MESSAGES[language].items():
                names = PLACEHOLDER.findall(template)
                values = {name: "X" for name in names}
                rendered = i18n.tr(language, key, **values)
                self.assertNotIn("{", rendered, key)
                for name in names:
                    self.assertNotIn("{" + name + "}", rendered, key)
                if names:
                    self.assertIn("X", rendered, key)
                else:
                    self.assertEqual(rendered, template, key)


if __name__ == "__main__":
    unittest.main()
