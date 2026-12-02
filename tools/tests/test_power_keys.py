"""The power menu shows up in the cheat sheet and the doctor's expectations."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ashlar_doctor as doc  # noqa: E402
from ashlar_keys import describe  # noqa: E402


class PowerMenuKeysTest(unittest.TestCase):
    def test_cheat_sheet_lists_it_under_system(self):
        self.assertEqual(describe("kwin", "PowerMenu", "Power Menu (lock, log out, reboot, shut down)"),
                         ("System", "Power menu: lock, log out, suspend, reboot, shut down"))

    def test_doctor_expects_meta_x_from_the_power_menu_script(self):
        self.assertIn(("kwin", "PowerMenu", "Meta+X", "ashlar-power-menu"), doc.EXPECTED_SHORTCUTS)
        self.assertIn("ashlar-power-menu", doc.SCRIPTS)

    def test_doctor_warns_when_the_power_menu_is_left_in_test_mode(self):
        self.assertEqual(doc.check_power({}), [])
        self.assertEqual(doc.check_power({"power_dry_run": False}), [])
        [r] = doc.check_power({"power_dry_run": True})
        self.assertEqual(r["status"], "warn")
        self.assertIn("ashlar-power-dryrun", r["fix"])
        self.assertIn(doc.check_power, doc.CHECKS)


if __name__ == "__main__":
    unittest.main()
