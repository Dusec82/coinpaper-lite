import hashlib
import shutil
import sys
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import ROOT, tempdir

sys.path.insert(0, str(ROOT))
import build

DOCUMENTS = (
    "PRIVACY.md",
    "PRIVACY.ru.md",
    "SECURITY.md",
    "SECURITY.ru.md",
)


class BuildArchiveTest(unittest.TestCase):
    def setUp(self):
        self.base = tempdir(self)

    def copy_source(self, name):
        root = self.base / name
        root.mkdir(parents=True)
        for source, archive_name in build.package_files():
            destination = root / archive_name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
        return root

    def test_archive_contains_bilingual_privacy_and_security(self):
        root = self.copy_source("source")
        with patch.object(build, "ROOT", root):
            archive_path = Path(build.build())
        self.assertEqual(archive_path.parent, root / "dist")
        with zipfile.ZipFile(archive_path) as archive:
            names = archive.namelist()
            self.assertEqual(len(names), len(set(names)))
            for name in (
                    "LICENSE", "README.md", "README.ru.md",
                    "CHANGELOG.md", "CHANGELOG.ru.md",
                    "install.py", "install.sh", "uninstall.sh",
                    "coinpaper-lite", "coinpaper_lite/__init__.py",
                    "coinpaper_lite/wallpaper.qml", *DOCUMENTS):
                self.assertIn(name, names)
            for document in DOCUMENTS:
                data = archive.read(document)
                self.assertEqual(
                    data, (root / document).read_bytes())
                self.assertEqual(
                    data, (ROOT / document).read_bytes())
                info = archive.getinfo(document)
                self.assertEqual(
                    info.date_time, (1980, 1, 1, 0, 0, 0))
                self.assertEqual(
                    (info.external_attr >> 16) & 0o777, 0o644)
            for executable in (
                    "coinpaper-lite", "install.py",
                    "install.sh", "uninstall.sh"):
                info = archive.getinfo(executable)
                self.assertEqual(
                    (info.external_attr >> 16) & 0o777, 0o755)
            self.assertFalse(any(
                name.startswith(("tests/", "dist/"))
                or "__pycache__" in name
                or name.endswith(".pyc")
                for name in names))
            for readme in ("README.md", "README.ru.md"):
                text = archive.read(readme).decode("utf-8")
                for document in DOCUMENTS:
                    if f"]({document})" in text:
                        self.assertIn(document, names)

    def test_build_is_reproducible_in_independent_trees(self):
        first_root = self.copy_source("first")
        second_root = self.copy_source("second")
        with patch.object(build, "ROOT", first_root):
            first_path = Path(build.build())
        with patch.object(build, "ROOT", second_root):
            second_path = Path(build.build())
        first = first_path.read_bytes()
        second = second_path.read_bytes()
        self.assertEqual(
            hashlib.sha256(first).hexdigest(),
            hashlib.sha256(second).hexdigest())
        self.assertEqual(first, second)
        with patch.object(build, "ROOT", first_root):
            again = Path(build.build()).read_bytes()
        self.assertEqual(first, again)
        with zipfile.ZipFile(first_path) as archive:
            names = archive.namelist()
            self.assertEqual(sorted(names), sorted(set(names)))
        with zipfile.ZipFile(second_path) as archive:
            self.assertEqual(names, archive.namelist())

    def test_build_requires_all_privacy_and_security_files(self):
        missing_file_root = self.copy_source("missing-file")
        (missing_file_root / "SECURITY.ru.md").unlink()
        with patch.object(build, "ROOT", missing_file_root):
            with self.assertRaisesRegex(
                    ValueError, "missing package file"):
                build.build()

        missing_manifest_root = self.copy_source("missing-manifest")
        original = build.package_files

        def without_documents():
            for source, archive_name in original():
                if archive_name not in DOCUMENTS:
                    yield source, archive_name

        with patch.object(build, "ROOT", missing_manifest_root), \
                patch.object(
                    build, "package_files", without_documents):
            with self.assertRaisesRegex(
                    ValueError, "archive is missing"):
                build.build()


if __name__ == "__main__":
    unittest.main()
