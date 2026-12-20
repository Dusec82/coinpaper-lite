"""Build the portable XFCE hardware test kit for 0.1.0-alpha.11."""
import hashlib
from pathlib import Path
import stat
import zipfile

ROOT = Path(__file__).resolve().parent
VERSION = "0.1.0-alpha.11"
LABEL = "alpha11"
ARCHIVE_NAME = f"coinpaper-lite-{VERSION}.zip"
EXPECTED_ARCHIVE_SHA256 = (
    "837bf6af7bfd93cbd2dfc87988605308a1ae03f5850dc30a67ca9865449b843b"
)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def kit_files():
    archive = ROOT / "dist" / ARCHIVE_NAME
    if not archive.is_file():
        raise SystemExit(f"missing application archive: {archive}")
    archive_data = archive.read_bytes()
    digest = sha256(archive_data)
    if digest != EXPECTED_ARCHIVE_SHA256:
        raise SystemExit(
            f"unexpected SHA-256 for {archive}: {digest}")
    files = {
        ARCHIVE_NAME: archive_data,
        "README.ru.md": (ROOT / "README.xfce-kit.ru.md").read_bytes(),
        "xfce-extended-test.py": (ROOT / "xfce-extended-test.py").read_bytes(),
    }
    manifest = "".join(
        f"{sha256(files[name])}  {name}\n"
        for name in sorted(files)
    ).encode("utf-8")
    files["SHA256SUMS"] = manifest
    return files


def build():
    out = ROOT / "dist" / f"Coinpaper-Lite-XFCE-{LABEL}-Test.zip"
    files = kit_files()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in sorted(files):
            item = zipfile.ZipInfo(name)
            executable = name == "xfce-extended-test.py"
            item.external_attr = (
                stat.S_IFREG | (0o755 if executable else 0o644)
            ) << 16
            archive.writestr(item, files[name], compress_type=zipfile.ZIP_DEFLATED)
    return out


if __name__ == "__main__":
    path = build()
    print(f"{path} {sha256(path.read_bytes())} "
          f"{len(kit_files())} files")
