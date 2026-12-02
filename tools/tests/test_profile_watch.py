"""ashlar-profile-watch: the tiny C watcher behind the battery saver.

Runs it against a private D-Bus daemon with a fake power-profiles-daemon, and
checks it runs the handler with the profile at start and on every change.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
SRC = TOOLS / "profile-watch" / "ashlar-profile-watch.c"

try:
    from jeepney import DBusAddress, MessageType, new_method_return, new_signal, MatchRule, HeaderFields
    from jeepney.bus_messages import message_bus
    from jeepney.io.blocking import open_dbus_connection
except ImportError:  # run with the helper venv
    DBusAddress = None

PATH = "/net/hadess/PowerProfiles"
IFACE = "net.hadess.PowerProfiles"


class FakePPD(threading.Thread):
    """Serves Properties.Get(ActiveProfile) and emits PropertiesChanged on demand."""

    def __init__(self, address):
        super().__init__(daemon=True)
        self.conn = open_dbus_connection(address)
        self.profile = "balanced"
        self.ready = threading.Event()
        self.stop = False

    def run(self):
        with self.conn.filter(MatchRule(type="method_call"), bufsize=64) as calls:
            self.conn.send_and_get_reply(message_bus.RequestName(IFACE))
            self.ready.set()
            while not self.stop:
                try:
                    msg = self.conn.recv_until_filtered(calls, timeout=0.2)
                except TimeoutError:
                    continue
                member = msg.header.fields.get(HeaderFields.member)
                if member == "Get":
                    self.conn.send(new_method_return(msg, "v", (("s", self.profile),)))
                elif member == "GetAll":
                    self.conn.send(new_method_return(msg, "a{sv}", ({"ActiveProfile": ("s", self.profile)},)))

    def change(self, profile, other_only=False):
        if not other_only:
            self.profile = profile
        changed = {"PerformanceDegraded": ("s", "")} if other_only else {"ActiveProfile": ("s", profile)}
        sig = new_signal(DBusAddress(PATH, interface="org.freedesktop.DBus.Properties"), "PropertiesChanged",
                         "sa{sv}as", (IFACE, changed, []))
        self.conn.send(sig)


@unittest.skipIf(DBusAddress is None, "needs jeepney (helper venv)")
@unittest.skipUnless(shutil.which("dbus-daemon") and shutil.which("cc"), "needs dbus-daemon and a C compiler")
class ProfileWatchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="profile-watch-test.", dir=os.environ.get("TMPDIR")))
        cls.binary = cls.tmp / "ashlar-profile-watch"
        subprocess.run(["cc", "-O2", "-Wall", "-Werror", "-o", str(cls.binary), str(SRC), "-lsystemd"], check=True)
        cls.bus = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address=1"],
                                   stdout=subprocess.PIPE, text=True)
        cls.address = cls.bus.stdout.readline().strip()

    @classmethod
    def tearDownClass(cls):
        cls.bus.kill()
        cls.bus.wait()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def lines(self, out, n, timeout=3.0):
        end = time.time() + timeout
        while time.time() < end:
            got = out.read_text().split() if out.exists() else []
            if len(got) >= n:
                return got
            time.sleep(0.02)
        return out.read_text().split() if out.exists() else []

    def test_runs_handler_at_start_and_on_each_change(self):
        ppd = FakePPD(self.address)
        ppd.start()
        self.assertTrue(ppd.ready.wait(3))
        out = self.tmp / "calls.txt"
        watcher = subprocess.Popen([str(self.binary), "sh", "-c", f'echo "$1" >> "{out}"', "handler"],
                                   env=dict(os.environ, ASHLAR_PROFILE_BUS=self.address),
                                   stdout=subprocess.DEVNULL)
        try:
            self.assertEqual(self.lines(out, 1), ["balanced"])
            ppd.change("power-saver")
            self.assertEqual(self.lines(out, 2), ["balanced", "power-saver"])
            ppd.change("power-saver", other_only=True)  # no ActiveProfile in it: ignored
            ppd.change("power-saver")                    # unchanged value: ignored
            ppd.change("balanced")
            self.assertEqual(self.lines(out, 3), ["balanced", "power-saver", "balanced"])
            time.sleep(0.3)
            self.assertEqual(out.read_text().split(), ["balanced", "power-saver", "balanced"])
            watcher.terminate()
            self.assertEqual(watcher.wait(3), 0, "SIGTERM is a clean stop")
        finally:
            watcher.kill()
            watcher.wait()
            ppd.stop = True
            ppd.join(2)
            ppd.conn.close()

    def test_stop_waits_for_a_running_handler(self):
        """systemd runs ExecStopPost (restore) once the main process exits: a switch
        still in progress must be finished by then."""
        ppd = FakePPD(self.address)
        ppd.start()
        self.assertTrue(ppd.ready.wait(3))
        out = self.tmp / "slow.txt"
        watcher = subprocess.Popen([str(self.binary), "sh", "-c", f'trap "" TERM; sleep 0.6; echo "$1" >> "{out}"',
                                    "handler"], env=dict(os.environ, ASHLAR_PROFILE_BUS=self.address),
                                   stdout=subprocess.DEVNULL)
        try:
            time.sleep(0.2)
            watcher.terminate()
            self.assertEqual(watcher.wait(5), 0)
            self.assertTrue(out.exists() and out.read_text().split() == ["balanced"],
                            "watcher exited before its handler finished")
        finally:
            watcher.kill()
            watcher.wait()
            ppd.stop = True
            ppd.join(2)
            ppd.conn.close()

    def test_without_command_prints_usage(self):
        r = subprocess.run([str(self.binary)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)
        self.assertIn("usage", r.stderr)


if __name__ == "__main__":
    unittest.main()
