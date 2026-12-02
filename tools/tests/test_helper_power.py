"""ashlar-helper's power menu glue: it only acts on lines the menu prints, in dry-run never sends.

The helper is loaded from its file; ashlar_power.dbus_send is replaced so
no test can reach the real session.
"""
import importlib.machinery
import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
HELPER = TOOLS / "ashlar-helper"
sys.path.insert(0, str(TOOLS))
import ashlar_power  # noqa: E402


def load():
    loader = importlib.machinery.SourceFileLoader("helper_power_t", str(HELPER))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    return module


class PowerGlueTest(unittest.TestCase):
    def setUp(self):
        self.helper = load()
        self.sent = []
        self.orig_send = ashlar_power.dbus_send
        ashlar_power.dbus_send = self.sent.append
        self.tmp = tempfile.TemporaryDirectory()
        self.helper.POWER_LOG = os.path.join(self.tmp.name, "power.log")
        self.env = dict(os.environ)
        os.environ.pop("ASHLAR_POWER_DRY_RUN", None)
        os.environ["XDG_RUNTIME_DIR"] = self.tmp.name   # no flag file here

    def tearDown(self):
        ashlar_power.dbus_send = self.orig_send
        os.environ.clear(); os.environ.update(self.env)
        self.tmp.cleanup()

    def log(self):
        return Path(self.helper.POWER_LOG).read_text()

    def test_registered_method(self):
        self.assertIn("TogglePowerMenu", self.helper.METHODS)
        self.assertEqual(self.helper.METHODS["TogglePowerMenu"][0], "b")

    def test_dry_run_line_is_logged_and_not_sent(self):
        os.environ["ASHLAR_POWER_DRY_RUN"] = "1"
        self.assertTrue(self.helper.act_on_power("qml: HYPRPOWER run reboot", ["reboot", "cancel"]))
        self.assertEqual(self.sent, [])
        self.assertIn("HYPRPOWER dry-run reboot: qdbus6 org.kde.Shutdown /Shutdown org.kde.Shutdown.logoutAndReboot",
                      self.log())

    def test_flag_file_also_means_dry_run(self):
        Path(self.tmp.name, ashlar_power.DRY_RUN_FLAG).touch()
        self.assertTrue(self.helper.act_on_power("HYPRPOWER run shutdown", ["shutdown"]))
        self.assertEqual(self.sent, [])

    def test_real_run_sends(self):
        self.assertTrue(self.helper.act_on_power("HYPRPOWER run lock", ["lock"]))
        self.assertEqual([c.member for c in self.sent], ["Lock"])

    def test_entry_not_offered_is_refused(self):
        self.assertFalse(self.helper.act_on_power("HYPRPOWER run shutdown", ["lock", "cancel"]))
        self.assertEqual(self.sent, [])
        self.assertIn("refused", self.log())

    def test_other_output_is_ignored(self):
        self.assertFalse(self.helper.act_on_power("qml: some warning HYPRPOWERX", ["lock"]))
        self.assertFalse(self.helper.act_on_power("HYPRPOWER delete everything", ["lock"]))
        self.assertEqual(self.sent, [])

    def test_startup_does_not_import_power(self):
        load_src = ("import importlib.machinery, importlib.util, sys\n"
                    f"l = importlib.machinery.SourceFileLoader('helper', {str(HELPER)!r})\n"
                    "m = importlib.util.module_from_spec(importlib.util.spec_from_loader('helper', l)); l.exec_module(m)\n"
                    "print('ashlar_power' in sys.modules)")
        out = subprocess.run([sys.executable, "-c", load_src], capture_output=True, text=True, check=True).stdout
        self.assertEqual(out.strip(), "False")


if __name__ == "__main__":
    unittest.main()
