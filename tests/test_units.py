from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from coinpaper_lite.units import _exec_arg, service_unit


class UnitsTest(unittest.TestCase):
    def test_exec_arg_escaping(self):
        self.assertEqual(_exec_arg("/home/u/a$b/coinpaper-lite"),
                         "/home/u/a$$b/coinpaper-lite")
        self.assertEqual(_exec_arg("/home/u/100%/coinpaper-lite"),
                         "/home/u/100%%/coinpaper-lite")
        self.assertEqual(_exec_arg("/home/u/a b/coinpaper-lite"),
                         '"/home/u/a b/coinpaper-lite"')
        self.assertEqual(_exec_arg("/home/u/a$ b/coinpaper-lite"),
                         '"/home/u/a$$ b/coinpaper-lite"')
        with self.assertRaises(OSError):
            _exec_arg("/home/u/bad\npath/coinpaper-lite")
        with self.assertRaises(OSError):
            _exec_arg("/home/u/bad\x7fpath/coinpaper-lite")

    def test_service_unit_escapes_specials(self):
        unit = service_unit("/home/u/a$b/100%/coinpaper-lite")
        self.assertIn("ExecStart=/home/u/a$$b/100%%/coinpaper-lite apply", unit)

    def test_service_unit_does_not_freeze_desktop(self):
        unit = service_unit("/home/u/coinpaper-lite", "xfce")
        self.assertNotIn("Environment=XDG_CURRENT_DESKTOP", unit)


if __name__ == "__main__":
    unittest.main()
