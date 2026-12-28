"""Build a deterministic release archive from the pinned vendored core."""
from pathlib import Path
import argparse
import re
import stat
import zipfile

import delivery
from coinpaper_lite import __version__

ROOT = Path(__file__).resolve().parent
NAME = "coinpaper-lite"


def package_files():
    root = ROOT / "coinpaper_lite"
    yield ROOT / "LICENSE", "LICENSE"
    yield ROOT / "README.md", "README.md"
    yield ROOT / "README.ru.md", "README.ru.md"
    yield ROOT / "PRIVACY.md", "PRIVACY.md"
    yield ROOT / "PRIVACY.ru.md", "PRIVACY.ru.md"
    yield ROOT / "SECURITY.md", "SECURITY.md"
    yield ROOT / "SECURITY.ru.md", "SECURITY.ru.md"
    yield ROOT / "CHANGELOG.md", "CHANGELOG.md"
    yield ROOT / "CHANGELOG.ru.md", "CHANGELOG.ru.md"
    yield ROOT / "install.py", "install.py"
    yield ROOT / "install.sh", "install.sh"
    yield ROOT / "uninstall.sh", "uninstall.sh"
    yield ROOT / "coinpaper-lite", "coinpaper-lite"
    for path in sorted(root.rglob("*")):
        if path.is_dir() or "__pycache__" in path.parts or path.suffix == ".pyc":
            continue
        yield path, path.relative_to(ROOT).as_posix()


def build():
    files = delivery.check()
    if not re.fullmatch(delivery.VERSION, __version__):
        raise ValueError("invalid Lite version")
    archive_name = f"{NAME}-{__version__}.zip"
    for doc in ("README.md", "README.ru.md"):
        text = (ROOT / doc).read_text(encoding="utf-8")
        if not text.splitlines()[0].endswith(" · " + __version__):
            raise ValueError("incorrect version heading in " + doc)
        if archive_name not in text:
            raise ValueError("download archive name is missing in " + doc)
    entries = []
    for path, name in package_files():
        if not path.is_file():
            raise ValueError("missing package file: " + str(path))
        if name.startswith("/") or ".." in Path(name).parts:
            raise ValueError("unsafe archive path: " + name)
        entries.append((name, path.read_bytes()))
    expected = {"LICENSE", "README.md", "README.ru.md",
                "PRIVACY.md", "PRIVACY.ru.md",
                "SECURITY.md", "SECURITY.ru.md", "install.py",
                "install.sh", "uninstall.sh", "coinpaper-lite",
                "coinpaper_lite/__init__.py", "coinpaper_lite/wallpaper.qml"}
    expected.update("coinpaper_lite/core/" + name for name in files + ["origin.json"])
    names = {name for name, _ in entries}
    if not expected <= names:
        raise ValueError("archive is missing: " + sorted(expected - names)[0])
    out = ROOT / "dist" / archive_name
    out.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in entries:
            item = zipfile.ZipInfo(name)
            executable = (name in ("coinpaper-lite", "install.py", "install.sh", "uninstall.sh")
                          or name.endswith("/build.sh"))
            item.external_attr = (stat.S_IFREG | (0o755 if executable else 0o644)) << 16
            archive.writestr(item, data, compress_type=zipfile.ZIP_DEFLATED)
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repository", nargs="?", help="verify against a local core repository")
    args = parser.parse_args()
    if args.repository:
        delivery.verify(args.repository)
    print(build())
