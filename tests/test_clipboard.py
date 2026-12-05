"""Shortcut detection across keyboard layouts."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "code"))
from bp_clipboard import shortcut_letter  # noqa: E402


class ShortcutTests(unittest.TestCase):
    def test_layouts(self):
        self.assertEqual(shortcut_letter("v", 55, "linux"), "v")
        self.assertEqual(shortcut_letter("V", 86, "win32"), "v")        # Caps Lock
        self.assertEqual(shortcut_letter("Arabic_ra", 55, "linux"), "v")
        self.assertEqual(shortcut_letter("??", 86, "win32"), "v")
        self.assertEqual(shortcut_letter("a", 24, "linux"), "a")        # AZERTY
        self.assertEqual(shortcut_letter("k", 55, "linux"), "")         # remapped Latin layout


if __name__ == "__main__":
    unittest.main()
