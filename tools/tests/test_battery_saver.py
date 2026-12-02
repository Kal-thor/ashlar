"""Battery saver: the per-switch handler mode and the hand-off to the C watcher."""
import importlib.machinery
import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "ashlar-battery-saver"


def load():
    loader = importlib.machinery.SourceFileLoader("battery_saver_t", str(SCRIPT))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class BatterySaverTest(unittest.TestCase):
    def setUp(self):
        self.m = load()
        self.calls = []
        self.m.turn_on = lambda: self.calls.append("on")
        self.m.turn_off = lambda: self.calls.append("off")

    def run_main(self, *args):
        old = sys.argv
        sys.argv = ["ashlar-battery-saver", *args]
        try:
            return self.m.main()
        finally:
            sys.argv = old

    def test_follow_power_saver_turns_on(self):
        self.assertEqual(self.run_main("--follow", "power-saver"), 0)
        self.assertEqual(self.calls, ["on"])

    def test_follow_finishes_its_switch_when_the_service_stops(self):
        """systemd SIGTERMs the whole cgroup on stop; a half-done switch would lose what it saved.
        The handler ignores SIGTERM and ExecStopPost=--off restores afterwards."""
        import signal
        seen = []
        self.m.turn_on = lambda: seen.append(signal.getsignal(signal.SIGTERM))
        old = signal.getsignal(signal.SIGTERM)
        try:
            self.run_main("--follow", "power-saver")
        finally:
            signal.signal(signal.SIGTERM, old)
        self.assertEqual(seen, [signal.SIG_IGN])

    def test_follow_other_profiles_turn_off(self):
        self.run_main("--follow", "balanced")
        self.run_main("--follow", "performance")
        self.assertEqual(self.calls, ["off", "off"])

    def test_watch_mode_hands_over_to_the_c_watcher(self):
        with tempfile.TemporaryDirectory() as d:
            watcher = Path(d, "ashlar-profile-watch")
            watcher.write_text("#!/bin/sh\n")
            watcher.chmod(0o755)
            self.m.WATCHER = watcher
            seen = []
            def execv(path, argv):  # the real one never returns
                seen.append((path, argv))
                raise SystemExit(0)
            self.m.os.execv = execv
            self.m.watch = lambda: self.fail("python watcher used although the C one exists")
            with self.assertRaises(SystemExit):
                self.run_main()
        self.assertEqual(seen[0][0], str(watcher))
        self.assertEqual(seen[0][1][1:], [str(SCRIPT), "--follow"])

    def test_watch_mode_falls_back_to_python_without_the_binary(self):
        self.m.WATCHER = Path("/nonexistent/ashlar-profile-watch")
        self.m.watch = lambda: 7
        self.assertEqual(self.run_main(), 7)

    def test_inactive_transparency_pauses_by_default(self):
        """Translucent windows force blending of everything behind them: pause it in Power Save."""
        m = load()
        self.assertTrue(m.DEFAULTS["InactiveOpacity"])
        self.assertEqual(m.EFFECTS["InactiveOpacity"], ["ashlar_inactive_opacity"])
        loaded = {"ashlar_inactive_opacity"}
        kwin_calls, writes = [], []
        m.kwin = lambda method, *a: (kwin_calls.append((method, *a)),
                                     "true" if method == "isEffectLoaded" and a[0] in loaded else "")[1]
        m.read = lambda f, g, k: None
        m.write = lambda f, g, k, v, notify=False: writes.append((g, k, v))
        m.notify = lambda text: None
        m.load_state = lambda: {"active": False, "saved": []}
        saved = []
        m.save_state = lambda s: saved.append(s)
        m.setting = lambda key: key == "InactiveOpacity"
        m.turn_on()
        self.assertIn(("unloadEffect", "ashlar_inactive_opacity"), kwin_calls)
        self.assertIn(("Plugins", "ashlar_inactive_opacityEnabled", "false"), writes)
        self.assertEqual(saved[-1]["saved"][0]["effect"], "ashlar_inactive_opacity")

    def test_handler_mode_does_not_import_jeepney(self):
        code = ("import importlib.machinery, importlib.util, sys\n"
                f"l = importlib.machinery.SourceFileLoader('bs', {str(SCRIPT)!r})\n"
                "m = importlib.util.module_from_spec(importlib.util.spec_from_loader('bs', l)); l.exec_module(m)\n"
                "print('jeepney' in sys.modules)")
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout
        self.assertEqual(out.strip(), "False")


if __name__ == "__main__":
    unittest.main()
