import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ashlar_power as hp


class NoActivation(unittest.TestCase):
    def test_check_calls_never_starts_an_unowned_service(self):
        calls = []
        def fake(bus, dest, path, iface, member, sig="", args=(), timeout=10):
            calls.append((dest, member))
            if member == "NameHasOwner":
                return (args[0] != "org.kde.Shutdown",)
            if member == "ListActivatableNames":
                return (["org.kde.Shutdown"],)
            raise AssertionError("introspection of a running service is not under test here")
        old = hp._call
        hp._call = fake
        try:
            with self.assertRaises(hp.NotRunning):
                hp.introspect("session", "org.kde.Shutdown", "/Shutdown")
        finally:
            hp._call = old
        self.assertNotIn(("org.kde.Shutdown", "Introspect"), calls)


if __name__ == "__main__":
    unittest.main()
