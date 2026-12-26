import json
import math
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

    def test_southern_hemisphere_landscape_clock(self):
        from PySide6.QtCore import QObject, QUrl
        from PySide6.QtQuick import QQuickView
        from PySide6.QtTest import QTest
        from scripts.cities import search
        from coinpaper_lite.render import CORE, QML, _application

        _application()
        view = QQuickView()
        self.addCleanup(view.deleteLater)
        view.setResizeMode(QQuickView.SizeRootObjectToView)
        view.resize(640, 360)
        view.setSource(QUrl.fromLocalFile(str(QML)))
        stage = view.rootObject()
        self.assertIsNotNone(stage, view.errors())
        for key, value in (
                ("motion", False), ("mode", "Landscape"),
                ("inputAssets", (CORE / "assets.json").read_text()),
                ("inputRows", json.dumps(self.snapshot)),
                ("now", 1720774800000), ("symbol", "BTC"),
                ("period", "24H")):
            self.assertTrue(stage.setProperty(key, value), key)
        view.show()
        QTest.qWait(100)

        def clock_for(city_name):
            self.assertTrue(stage.setProperty("city", search(city_name)[0]))
            QTest.qWait(100)
            self.assertEqual(stage.property("displayed"), "Landscape")
            layers = [obj for obj in stage.findChildren(QObject)
                      if obj.metaObject().indexOfProperty("clock") >= 0]
            self.assertEqual(len(layers), 1)
            return layers[0].property("clock").toVariant()

        # Fixed 2024-07-12T09:00Z cases from Core tests/sky_reference.json:
        # (azimuth, altitude) in degrees for the Sun and Moon.
        cases = (
            (clock_for("Moscow"), False,
             (165.464615, 55.502495), (98.766468, 4.237719)),
            (clock_for("Sydney"), True,
             (281.185404, -23.192841), (309.245527, 43.735835)),
        )
        rad = math.pi / 180
        for clock, south, sun, moon in cases:
            side = 1 if south else -1
            for key, (azimuth, altitude) in (("sun", sun), ("moon", moon)):
                actual = clock if key == "sun" else clock["moon"]
                expected_x = (.525 + side * .345
                              * math.sin(azimuth * rad) * math.cos(altitude * rad))
                expected_y = .455 - .35 * math.sin(altitude * rad)
                self.assertAlmostEqual(actual["x"], expected_x, delta=0.002)
                self.assertAlmostEqual(actual["y"], expected_y, delta=0.002)
        view.close()


if __name__ == "__main__":
    unittest.main()
