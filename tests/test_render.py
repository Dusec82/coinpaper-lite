import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import ROOT, make_snapshot, tempdir

from PySide6.QtGui import QImage
from scripts.cities import search
from coinpaper_lite.render import RenderError, render_snapshot


class RenderTest(unittest.TestCase):
    def setUp(self):
        self.base = tempdir(self)
        self.snapshot = make_snapshot(trend=8, end=1720785600)
        self.city = search("Moscow")[0]

    def render(self, name, **updates):
        options = dict(
            snapshot=self.snapshot, city=self.city, scene="Landscape",
            symbol="BTC", period="24H", width=640, height=360,
            stale_text="STALE DATA", now_ms=1720785600 * 1000)
        options.update(updates)
        return render_snapshot(self.base / name, **options)

    def test_exchange_label_clears_desktop_panel(self):
        from PySide6.QtCore import QObject, QUrl
        from PySide6.QtQuick import QQuickView
        from coinpaper_lite.render import CORE, QML, _application

        _application()
        view = QQuickView()
        self.addCleanup(view.deleteLater)
        view.setSource(QUrl.fromLocalFile(str(QML)))
        stage = view.rootObject()
        self.assertIsNotNone(stage, view.errors())
        for key, value in (("motion", False), ("city", self.city),
                           ("inputAssets", (CORE / "assets.json").read_text()),
                           ("inputRows", json.dumps(self.snapshot))):
            self.assertTrue(stage.setProperty(key, value))
        label = stage.findChild(QObject, "exchangeLabel")
        self.assertIsNotNone(label)
        self.assertEqual(label.property("text"), "Coinbase")
        for scene in ("Aurora", "Landscape", "Zen", "Terminal", "Blueprint"):
            stage.setProperty("mode", scene)
            self.assertEqual(stage.property("displayed"), scene)
            for width, height in ((1280, 720), (1920, 1080), (3840, 2160)):
                with self.subTest(scene=scene, height=height):
                    stage.setWidth(width)
                    stage.setHeight(height)
                    margin = height - label.y() - label.height()
                    self.assertGreaterEqual(margin * 720 / height, 54 - 0.5)
                    self.assertLessEqual(margin, height * .08)
                    self.assertAlmostEqual(label.x() + label.width() / 2, width / 2, delta=1)

    def test_render_frame(self):
        result = self.render("frame.png")
        self.assertEqual((result["width"], result["height"]), (640, 360))
        self.assertEqual(result["displayed"], "Landscape")
        self.assertFalse(result["stale"])
        self.assertGreater(result["bytes"], 10000)
        self.assertEqual(len(result["sha256"]), 64)
        self.assertGreater(result["render_ms"], 0)
        image = QImage(result["path"])
        self.assertEqual((image.width(), image.height()), (640, 360))
        colors = {image.pixel(x, y) for x in range(0, 640, 80) for y in range(0, 360, 45)}
        self.assertGreater(len(colors), 5)
        # A clipped GLX surface shows only the bottom-left 100x100 pixels.
        upper = {image.pixel(x, y) for x in range(120, 640, 40) for y in range(0, 240, 40)}
        self.assertGreater(len(upper), 5)

    def test_stale_frame(self):
        result = self.render("stale.png", now_ms=1720785600 * 1000 + 901000)
        self.assertTrue(result["stale"])

    def test_invalid_snapshot_keeps_existing_file(self):
        output = self.base / "keep.png"
        output.write_bytes(b"old")
        bad = dict(self.snapshot, bars=[])
        with self.assertRaises(RenderError):
            self.render("keep.png", snapshot=bad)
        self.assertEqual(output.read_bytes(), b"old")
        with self.assertRaises(RenderError):
            self.render("missing.png", symbol="ETH")
        self.assertFalse((self.base / "missing.png").exists())

    def test_all_scenes_and_sizes(self):
        for index, scene in enumerate(("Aurora", "Zen", "Terminal", "Blueprint")):
            result = self.render(f"{scene}.png", scene=scene,
                                 width=320 + index * 16, height=240 + index * 9)
            self.assertEqual(result["displayed"], scene)
            self.assertEqual((result["width"], result["height"]),
                             (320 + index * 16, 240 + index * 9))


if __name__ == "__main__":
    unittest.main()
