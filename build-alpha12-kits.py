"""Build the alpha.12 short XFCE and MATE hardware test kits."""
import hashlib
from pathlib import Path
import stat
import zipfile

ROOT = Path(__file__).resolve().parent
VERSION = "0.1.0-alpha.12"
LABEL = "alpha12"
ARCHIVE_NAME = f"coinpaper-lite-{VERSION}.zip"
ALPHA11_ARCHIVE = "coinpaper-lite-0.1.0-alpha.11.zip"
EXPECTED_ALPHA11_SHA256 = (
    "837bf6af7bfd93cbd2dfc87988605308a1ae03f5850dc30a67ca9865449b843b"
)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def checksum_manifest(files):
    return "".join(
        f"{sha256(files[name])}  {name}\n" for name in sorted(files)
    ).encode("utf-8")


def archive_bytes(name, *, expected_sha256=None):
    archive = ROOT / "dist" / name
    if not archive.is_file():
        raise SystemExit(f"missing application archive: {archive}")
    data = archive.read_bytes()
    if expected_sha256 is not None:
        digest = sha256(data)
        if digest != expected_sha256:
            raise SystemExit(
                f"unexpected SHA-256 for {archive}: {digest}")
    return data


def write_kit(out_name, files, *, executable=()):
    files = dict(files)
    files["SHA256SUMS"] = checksum_manifest(files)
    out = ROOT / "dist" / out_name
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in sorted(files):
            item = zipfile.ZipInfo(name)
            mode = 0o755 if name in executable else 0o644
            item.external_attr = (stat.S_IFREG | mode) << 16
            archive.writestr(
                item, files[name], compress_type=zipfile.ZIP_DEFLATED)
    return out, len(files)


def xfce_files():
    alpha12 = archive_bytes(ARCHIVE_NAME)
    alpha11 = archive_bytes(
        ALPHA11_ARCHIVE, expected_sha256=EXPECTED_ALPHA11_SHA256)
    return {
        ARCHIVE_NAME: alpha12,
        ALPHA11_ARCHIVE: alpha11,
        "README.ru.md": (
            ROOT / "README.xfce-alpha12-check.ru.md").read_bytes(),
        "xfce-alpha12-check.py": (
            ROOT / "xfce-alpha12-check.py").read_bytes(),
    }


def mate_files():
    return {
        ARCHIVE_NAME: archive_bytes(ARCHIVE_NAME),
        "README.ru.md": (ROOT / "README.mate-alpha12-check.ru.md").read_bytes(),
        "CHECKLIST.ru.md": (ROOT / "MATE-CHECKLIST.ru.md").read_bytes(),
        "mate-alpha12-check.py": (ROOT / "mate-alpha12-check.py").read_bytes(),
    }


def build():
    if not (ROOT / "dist" / ARCHIVE_NAME).is_file():
        raise SystemExit(
            "final alpha.12 archive is not built yet: dist/" + ARCHIVE_NAME)
    xfce, xfce_count = write_kit(
        f"Coinpaper-Lite-XFCE-{LABEL}-Test.zip",
        xfce_files(), executable=("xfce-alpha12-check.py",))
    mate, mate_count = write_kit(
        f"Coinpaper-Lite-MATE-{LABEL}-Test.zip",
        mate_files(), executable=("mate-alpha12-check.py",))
    return (xfce, xfce_count, mate, mate_count)


if __name__ == "__main__":
    xfce, xfce_count, mate, mate_count = build()
    for path, count in ((xfce, xfce_count), (mate, mate_count)):
        print(f"{path} {sha256(path.read_bytes())} {count} files")
