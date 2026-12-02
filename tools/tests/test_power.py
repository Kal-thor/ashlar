"""Power menu (Meta+X): which entries show, the exact D-Bus calls, and dry-run safety.

Nothing here talks to the real session bus: every test passes its own fake
`send`, and the one that would execute asserts the fake got the call.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ashlar_power as power  # noqa: E402

ALL_YES = {m: "yes" for m in ("CanSuspend", "CanHibernate", "CanReboot", "CanPowerOff", "CanRebootToFirmwareSetup")}
DEFAULTS = power.parse_settings({})


def ids(entries):
    return [e["id"] for e in entries]


class MenuEntriesTest(unittest.TestCase):
    def test_default_order_with_everything_available(self):
        self.assertEqual(ids(power.menu(ALL_YES, DEFAULTS)),
                         ["lock", "suspend", "hibernate", "logout", "reboot", "firmware", "shutdown", "cancel"])

    def test_hibernate_hidden_when_logind_says_na(self):
        caps = dict(ALL_YES, CanHibernate="na")
        self.assertNotIn("hibernate", ids(power.menu(caps, DEFAULTS)))

    def test_firmware_hidden_when_not_supported(self):
        caps = dict(ALL_YES, CanRebootToFirmwareSetup="no")
        self.assertNotIn("firmware", ids(power.menu(caps, DEFAULTS)))

    def test_challenge_still_shows_the_entry(self):
        """'challenge' means polkit will ask for a password, which is fine."""
        caps = dict(ALL_YES, CanSuspend="challenge")
        self.assertIn("suspend", ids(power.menu(caps, DEFAULTS)))

    def test_missing_capability_hides_entries_that_need_one(self):
        self.assertEqual(ids(power.menu({}, DEFAULTS)), ["lock", "logout", "cancel"])

    def test_settings_choose_entries_and_cancel_always_stays_last(self):
        cfg = power.parse_settings({"Entries": "reboot, lock,bogus"})
        self.assertEqual(ids(power.menu(ALL_YES, cfg)), ["lock", "reboot", "cancel"])

    def test_destructive_flags_and_unique_mnemonics(self):
        entries = power.menu(ALL_YES, DEFAULTS)
        self.assertEqual({e["id"] for e in entries if e["destructive"]}, {"logout", "reboot", "firmware", "shutdown"})
        keys = [e["key"] for e in entries]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual({e["id"]: e["key"] for e in entries},
                         {"lock": "l", "suspend": "s", "hibernate": "h", "logout": "o", "reboot": "r",
                          "firmware": "f", "shutdown": "p", "cancel": "c"})

    def test_every_entry_has_a_label_and_an_icon_name(self):
        for e in power.menu(ALL_YES, DEFAULTS):
            self.assertTrue(e["label"] and e["icon"], e)


class SettingsTest(unittest.TestCase):
    def test_defaults(self):
        self.assertEqual(DEFAULTS["confirm"], "countdown")
        self.assertEqual(DEFAULTS["seconds"], 5)
        self.assertTrue(DEFAULTS["hints"])

    def test_unknown_confirm_style_falls_back_to_countdown(self):
        """A destructive action must never run without a confirm step or countdown."""
        self.assertEqual(power.parse_settings({"Confirm": "none"})["confirm"], "countdown")
        self.assertEqual(power.parse_settings({"Confirm": "confirm"})["confirm"], "confirm")

    def test_seconds_are_clamped(self):
        self.assertEqual(power.parse_settings({"CountdownSeconds": "0"})["seconds"], 1)
        self.assertEqual(power.parse_settings({"CountdownSeconds": "500"})["seconds"], 60)
        self.assertEqual(power.parse_settings({"CountdownSeconds": "x"})["seconds"], 5)

    def test_hints_off(self):
        self.assertFalse(power.parse_settings({"ShowHints": "false"})["hints"])


class CallsTest(unittest.TestCase):
    """The exact calls; tools/ashlar_power.py --check-calls verifies them against live introspection."""

    def strings(self, action):
        return [power.describe(c) for c in power.ACTIONS[action]["calls"]]

    def test_lock_uses_the_screensaver_interface(self):
        self.assertEqual(self.strings("lock"),
                         ["qdbus6 org.freedesktop.ScreenSaver /ScreenSaver org.freedesktop.ScreenSaver.Lock"])

    def test_session_ends_go_through_ksmserver_shutdown_without_the_kde_prompt(self):
        self.assertEqual(self.strings("logout"), ["qdbus6 org.kde.Shutdown /Shutdown org.kde.Shutdown.logout"])
        self.assertEqual(self.strings("reboot"), ["qdbus6 org.kde.Shutdown /Shutdown org.kde.Shutdown.logoutAndReboot"])
        self.assertEqual(self.strings("shutdown"),
                         ["qdbus6 org.kde.Shutdown /Shutdown org.kde.Shutdown.logoutAndShutdown"])

    def test_sleep_goes_through_logind(self):
        base = "busctl --system call org.freedesktop.login1 /org/freedesktop/login1 org.freedesktop.login1.Manager"
        self.assertEqual(self.strings("suspend"), [f"{base} Suspend b true"])
        self.assertEqual(self.strings("hibernate"), [f"{base} Hibernate b true"])

    def test_firmware_sets_the_flag_then_reboots_through_ksmserver(self):
        self.assertEqual(self.strings("firmware"), [
            "busctl --system call org.freedesktop.login1 /org/freedesktop/login1 "
            "org.freedesktop.login1.Manager SetRebootToFirmwareSetup b true",
            "qdbus6 org.kde.Shutdown /Shutdown org.kde.Shutdown.logoutAndReboot"])


class RunTest(unittest.TestCase):
    def setUp(self):
        self.sent, self.logged = [], []

    def run_action(self, action, allowed=None, dry_run=False):
        allowed = ids(power.menu(ALL_YES, DEFAULTS)) if allowed is None else allowed
        return power.run(action, allowed, dry_run=dry_run, send=self.sent.append, log=self.logged.append)

    def test_dry_run_logs_the_calls_and_sends_nothing(self):
        self.assertTrue(self.run_action("reboot", dry_run=True))
        self.assertEqual(self.sent, [])
        self.assertEqual(self.logged, ["HYPRPOWER dry-run reboot: qdbus6 org.kde.Shutdown /Shutdown "
                                       "org.kde.Shutdown.logoutAndReboot"])

    def test_real_run_sends_every_call_in_order(self):
        self.assertTrue(self.run_action("firmware"))
        self.assertEqual([c.member for c in self.sent], ["SetRebootToFirmwareSetup", "logoutAndReboot"])
        self.assertEqual(self.logged, ["HYPRPOWER firmware"])

    def test_unknown_or_hidden_action_is_refused(self):
        self.assertFalse(self.run_action("rm -rf"))
        self.assertFalse(self.run_action("hibernate", allowed=["lock", "cancel"]))
        self.assertFalse(self.run_action("cancel"))
        self.assertEqual(self.sent, [])

    def test_a_failing_first_call_stops_the_rest(self):
        def fail(call):
            raise RuntimeError("denied")
        ok = power.run("firmware", ["firmware"], dry_run=False, send=fail, log=self.logged.append)
        self.assertFalse(ok)
        self.assertTrue(any("denied" in line for line in self.logged))


class DryRunSwitchTest(unittest.TestCase):
    def test_env_var(self):
        self.assertTrue(power.dry_run_active({"ASHLAR_POWER_DRY_RUN": "1"}, "/nonexistent"))
        self.assertFalse(power.dry_run_active({"ASHLAR_POWER_DRY_RUN": "0"}, "/nonexistent"))

    def test_runtime_flag_file(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            self.assertFalse(power.dry_run_active({}, d))
            Path(d, power.DRY_RUN_FLAG).touch()
            self.assertTrue(power.dry_run_active({}, d))


INTROSPECT = """<node>
 <interface name="org.kde.Shutdown">
  <method name="logout"/>
  <method name="logoutAndReboot"/>
 </interface>
 <interface name="org.freedesktop.login1.Manager">
  <method name="Suspend"><arg name="interactive" type="b" direction="in"/></method>
  <method name="ListSessions"><arg type="a(susso)" direction="out"/></method>
 </interface>
</node>"""


class IntrospectionTest(unittest.TestCase):
    def test_matching_method_and_signature(self):
        self.assertTrue(power.call_matches(INTROSPECT, power.ACTIONS["logout"]["calls"][0]))
        self.assertTrue(power.call_matches(INTROSPECT, power.ACTIONS["suspend"]["calls"][0]))

    def test_missing_method_or_wrong_signature(self):
        self.assertFalse(power.call_matches(INTROSPECT, power.ACTIONS["shutdown"]["calls"][0]))
        wrong = power.ACTIONS["suspend"]["calls"][0]._replace(sig="", args=())
        self.assertFalse(power.call_matches(INTROSPECT, wrong))


class MenuDataTest(unittest.TestCase):
    def test_json_for_the_window(self):
        data = power.menu_data(dict(ALL_YES, CanHibernate="na"), DEFAULTS, dry_run=True, key_label="Meta+X")
        self.assertEqual(data["confirm"], "countdown")
        self.assertEqual(data["seconds"], 5)
        self.assertTrue(data["dryRun"])
        self.assertEqual(data["keyLabel"], "Meta+X")
        self.assertNotIn("hibernate", ids(data["entries"]))


if __name__ == "__main__":
    unittest.main()
