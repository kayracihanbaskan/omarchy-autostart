"""Regression tests for autostart.py. Run: python3 -m unittest discover -s tests"""

import importlib.util
import os
import pathlib
import tempfile
import unittest

HELPER = pathlib.Path(__file__).resolve().parent.parent / "autostart.py"

HYPR = """-- Extra autostart processes.
-- o.launch_on_start("my-service")
o.exec_on_start("$HOME/.local/bin/thing")
"""

DESKTOP = """[Desktop Entry]
Type=Application
Name=Demo
Exec=demo --tray
"""


def load_helper(config_home, system_dir):
    os.environ["XDG_CONFIG_HOME"] = config_home
    os.environ["XDG_CONFIG_DIRS"] = system_dir
    os.environ["XDG_RUNTIME_DIR"] = config_home
    os.environ["XDG_CURRENT_DESKTOP"] = "Hyprland"
    spec = importlib.util.spec_from_file_location("autostart_under_test", HELPER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class AutostartTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = pathlib.Path(self.tmp.name)
        self.config = root / "config"
        self.system = root / "system"
        (self.config / "hypr").mkdir(parents=True)
        (self.config / "autostart").mkdir()
        (self.system / "autostart").mkdir(parents=True)
        self.hypr = self.config / "hypr" / "autostart.lua"
        self.hypr.write_text(HYPR)
        (self.system / "autostart" / "demo.desktop").write_text(DESKTOP)
        self.m = load_helper(str(self.config), str(self.system))

    def tearDown(self):
        self.tmp.cleanup()

    def entries(self):
        return {e["id"]: e for e in self.m.list_xdg() + self.m.list_hypr()}

    def test_lists_active_lines_but_not_commented_examples(self):
        ids = self.entries()
        self.assertIn('hypr:o.exec_on_start("$HOME/.local/bin/thing")', ids)
        self.assertNotIn('hypr:o.launch_on_start("my-service")', ids)
        self.assertTrue(ids["xdg:demo.desktop"]["enabled"])

    def test_hypr_off_then_on_restores_file(self):
        call = 'o.exec_on_start("$HOME/.local/bin/thing")'
        self.m.set_hypr(call, False)
        self.assertIn("-- off: " + call, self.hypr.read_text())
        self.m.set_hypr(call, True)
        self.assertEqual(self.hypr.read_text(), HYPR)

    def test_xdg_override_keeps_exec_when_switched_back_on(self):
        (self.config / "autostart" / "demo.desktop").write_text("[Desktop Entry]\nHidden=true\n")
        self.assertFalse(self.entries()["xdg:demo.desktop"]["enabled"])
        self.m.set_xdg("demo.desktop", True)
        text = (self.config / "autostart" / "demo.desktop").read_text()
        self.assertIn("Hidden=false", text)
        self.assertIn("Exec=demo --tray", text)

    def test_edit_between_read_and_write_is_not_lost(self):
        call = 'o.exec_on_start("$HOME/.local/bin/thing")'
        original = self.m.read_optional
        calls = {"n": 0}

        def counting_read(path):
            calls["n"] += 1
            # Call 1 is update_file's read; call 2 is write_atomic's check
            # just before the rename. An editor saves the file in between.
            if calls["n"] == 2:
                self.hypr.write_text(original(path) + 'o.launch_on_start("editor-added")\n')
            return original(path)

        self.m.read_optional = counting_read
        try:
            self.m.set_hypr(call, False)
        finally:
            self.m.read_optional = original
        text = self.hypr.read_text()
        self.assertIn('o.launch_on_start("editor-added")', text)
        self.assertIn("-- off: " + call, text)

    def test_gives_up_when_file_never_settles(self):
        self.m.read_optional = lambda path: HYPR + "-- changed %s\n" % os.urandom(4).hex()
        with self.assertRaises(OSError):
            self.m.set_hypr('o.exec_on_start("$HOME/.local/bin/thing")', False)

    def test_fifo_is_skipped_without_blocking(self):
        os.mkfifo(self.config / "autostart" / "trap.desktop")
        self.assertNotIn("xdg:trap.desktop", self.entries())

    def test_oversized_file_is_skipped(self):
        big = DESKTOP + "X-Pad=" + "a" * (self.m.MAX_FILE_BYTES + 10) + "\n"
        (self.config / "autostart" / "big.desktop").write_text(big)
        self.assertNotIn("xdg:big.desktop", self.entries())

    def test_oversized_hypr_file_is_refused_on_write(self):
        self.hypr.write_text(HYPR + "-- " + "a" * (self.m.MAX_FILE_BYTES + 10))
        with self.assertRaises(ValueError):
            self.m.set_hypr('o.exec_on_start("$HOME/.local/bin/thing")', False)

    def test_bad_names_are_refused(self):
        with self.assertRaises(ValueError):
            self.m.set_xdg("../escape.desktop", False)


if __name__ == "__main__":
    unittest.main()
