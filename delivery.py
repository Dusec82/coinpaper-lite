"""Verify or explicitly replace the vendored core using Git objects, never its working tree."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent
CORE = ROOT / "coinpaper_lite/core"
LOCK = ROOT / "core.lock"
LEGACY = ("v0.1.0-alpha.1", "80c09bb7ba3625f43894f8502e2a3ad7a7e882ba")
LEGACY_FILES = """LICENSE ORIGIN.md Stage.qml Aurora.qml Chart.qml LandscapeLayers.qml
Market.js Draft.js Colors.js Landscape.js Seasons.js Sky.js assets.json
aurora.frag aurora.frag.qsb curtains.frag curtains.frag.qsb build.sh
scripts/quotes.py scripts/cities.py data/NOTICE.md data/SunCalc-LICENSE.txt
data/SunCalc.mjs data/cities.db tools/build_cities.py""".split()
FILES = sorted(LEGACY_FILES + ["FeedState.qml", "SceneSelection.qml"])
VERSION = r"[0-9]+\.[0-9]+\.[0-9]+(?:-(?:alpha|beta|rc)\.[0-9]+)?"


def validate(tag, commit):
    if not re.fullmatch("v" + VERSION, tag) or not re.fullmatch("[a-f0-9]{40}", commit):
        raise ValueError("expected a version tag and a full lowercase commit SHA")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(info):
    return (json.dumps(info, indent=2) + "\n").encode()


def manifest(tag, commit, blobs):
    return encode(dict(tag=tag, commit=commit, files={k: sha(v) for k, v in blobs.items()}))


def lock_data(tag, commit, origin):
    return encode(dict(tag=tag, commit=commit, origin_sha256=sha(origin)))


def pinned():
    info = json.loads(LOCK.read_bytes())
    tag, commit = info["tag"], info["commit"]
    validate(tag, commit)
    return tag, commit


def contents():
    if CORE.is_symlink() or LOCK.is_symlink():
        raise ValueError("links are not allowed")
    blobs = {}
    for path in CORE.rglob("*"):
        if path.is_symlink() or not (path.is_dir() or path.is_file()):
            raise ValueError("unexpected core entry: " + str(path))
        if path.is_file():
            blobs[path.relative_to(CORE).as_posix()] = path.read_bytes()
    return blobs


def check():
    tag, commit = pinned()
    blobs = contents()
    names = LEGACY_FILES if (tag, commit) == LEGACY else FILES
    if set(blobs) != set(names) | {"origin.json"}:
        raise ValueError("unexpected or missing core files")
    origin = manifest(tag, commit, {k: blobs[k] for k in names})
    if blobs["origin.json"] != origin or LOCK.read_bytes() != lock_data(tag, commit, origin):
        raise ValueError("core content differs from pin")
    return names


def snapshot(repo, tag, commit):
    validate(tag, commit)

    def git(*args):
        return subprocess.check_output(
            ["git", "--no-replace-objects", "-C", str(repo), *args],
            stderr=subprocess.DEVNULL)

    try:
        actual = git("rev-parse", "--verify", "refs/tags/" + tag + "^{commit}").decode().strip()
    except subprocess.CalledProcessError:
        raise ValueError("tag does not exist: " + tag) from None
    if actual != commit:
        raise ValueError("tag does not resolve to expected commit")
    names = LEGACY_FILES if (tag, commit) == LEGACY else FILES
    if names == FILES and git("show", commit + ":runtime.txt") != ("\n".join(FILES) + "\n").encode():
        raise ValueError("review upstream file list before updating")
    blobs = {}
    entries = git("ls-tree", "-r", commit, "--", *names).decode().splitlines()
    for entry in entries:
        mode, kind, oid, name = entry.split()
        if mode not in ("100644", "100755") or kind != "blob" or name not in names:
            raise ValueError("invalid upstream entry: " + name)
        blobs[name] = git("cat-file", "blob", oid)
    if set(blobs) != set(names):
        raise ValueError("incomplete upstream core")
    if ('"Coinpaper-Core/' + tag[1:] + '"').encode() not in blobs["scripts/quotes.py"]:
        raise ValueError("core version mismatch")
    blobs = {k: blobs[k] for k in names}
    blobs["origin.json"] = manifest(tag, commit, blobs)
    return blobs


def verify(repo):
    check()
    if contents() != snapshot(repo, *pinned()):
        raise ValueError("core differs from tagged Git objects")


def update(repo, tag, commit):
    verify(repo)
    blobs = snapshot(repo, tag, commit)
    if (tag, commit) == pinned():
        return
    original = LOCK.read_bytes()
    with TemporaryDirectory(dir=CORE.parent) as tmp:
        staged = Path(tmp) / "new"
        previous = Path(tmp) / "old"
        for name, data in blobs.items():
            dest = staged / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        CORE.rename(previous)
        try:
            staged.rename(CORE)
            LOCK.write_bytes(lock_data(tag, commit, blobs["origin.json"]))
            check()
        except BaseException:
            if CORE.exists():
                CORE.rename(staged)
            previous.rename(CORE)
            LOCK.write_bytes(original)
            raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repository", type=Path)
    parser.add_argument("--update", nargs=2, metavar=("TAG", "SHA"))
    args = parser.parse_args()
    if args.update:
        update(args.repository, *args.update)
    verify(args.repository)
    print(*pinned())
