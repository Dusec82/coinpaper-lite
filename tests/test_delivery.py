import os
from pathlib import Path
import shutil
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import ROOT, tempdir

import delivery

CORE_REPO = Path(os.environ.get("COINPAPER_CORE_REPO",
                                str(ROOT.parent / "coinpaper-core")))
ALPHA1 = "v0.1.0-alpha.1"
ALPHA1_SHA = "80c09bb7ba3625f43894f8502e2a3ad7a7e882ba"
ALPHA2 = "v0.1.0-alpha.2"
ALPHA2_SHA = "9595b654d597da2b0e60ff5ae3f008b06c6c9796"
CURRENT = ("v0.1.1-alpha.1", "f6ef2a5f58458523faa396e1d422260d729921e0")
STABLE = ("v0.1.0", "923214f2616c45e850d37b888d596a8f38abae88")


class DeliveryTest(unittest.TestCase):
    def setUp(self):
        if not CORE_REPO.is_dir():
            self.skipTest("local coinpaper-core repository is unavailable")
        self.base = tempdir(self)
        self.core = self.base / "core"
        self.lock = self.base / "core.lock"
        shutil.copytree(delivery.CORE, self.core)
        shutil.copy2(delivery.LOCK, self.lock)
        patcher = patch.multiple(delivery, CORE=self.core, LOCK=self.lock)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_pin_and_git_original(self):
        self.assertEqual(delivery.pinned(), CURRENT)
        self.assertEqual(delivery.check(), delivery.FILES)
        self.assertEqual(len(delivery.FILES), 27)
        delivery.verify(CORE_REPO)

    def test_tamper_detection(self):
        path = self.core / "Stage.qml"
        path.write_bytes(path.read_bytes() + b"\n// changed\n")
        with self.assertRaises(ValueError):
            delivery.check()
        with self.assertRaises(ValueError):
            delivery.verify(CORE_REPO)
        # Rewriting the manifest and lock still cannot match Git objects.
        tag, commit = delivery.pinned()
        blobs = delivery.contents()
        origin = delivery.manifest(tag, commit, {key: blobs[key] for key in delivery.FILES})
        (self.core / "origin.json").write_bytes(origin)
        self.lock.write_bytes(delivery.lock_data(tag, commit, origin))
        self.assertEqual(delivery.check(), delivery.FILES)
        with self.assertRaises(ValueError):
            delivery.verify(CORE_REPO)

    def test_update_and_rollback(self):
        delivery.verify(CORE_REPO)
        delivery.update(CORE_REPO, ALPHA1, ALPHA1_SHA)
        self.assertEqual(delivery.pinned(), (ALPHA1, ALPHA1_SHA))
        self.assertEqual(delivery.check(), delivery.LEGACY_FILES)
        self.assertTrue((self.core / "Stage.qml").is_file())
        self.assertFalse((self.core / "FeedState.qml").exists())
        delivery.verify(CORE_REPO)
        delivery.update(CORE_REPO, ALPHA2, ALPHA2_SHA)
        self.assertEqual(delivery.check(), delivery.FILES)
        self.assertTrue((self.core / "FeedState.qml").is_file())
        delivery.verify(CORE_REPO)
        with self.assertRaises(ValueError):
            delivery.update(CORE_REPO, ALPHA2, ALPHA1_SHA)
        with self.assertRaises(ValueError):
            delivery.update(CORE_REPO, "v9.9.9", ALPHA2_SHA)
        delivery.update(CORE_REPO, *STABLE)
        self.assertEqual(delivery.pinned(), STABLE)
        delivery.update(CORE_REPO, *CURRENT)
        self.assertEqual(delivery.pinned(), CURRENT)
        delivery.verify(CORE_REPO)

    def test_bad_update_keeps_tree(self):
        before = (self.core / "Stage.qml").read_bytes()
        with self.assertRaises(ValueError):
            delivery.update(CORE_REPO, ALPHA1, "0" * 40)
        self.assertEqual(delivery.pinned(), CURRENT)
        self.assertEqual((self.core / "Stage.qml").read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
