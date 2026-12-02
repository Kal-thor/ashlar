"""ashlar-krohnkite-guard --read-only: report without recording the version it saw."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

GUARD = Path(__file__).resolve().parents[1] / "ashlar-krohnkite-guard"
INSTALLED = Path.home() / ".local/share/kwin/scripts/krohnkite"


@unittest.skipUnless(INSTALLED.is_dir(), "needs the installed Krohnkite package")
class GuardReadOnlyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        dest = self.home / ".local/share/kwin/scripts/krohnkite"
        shutil.copytree(INSTALLED, dest)
        (self.home / ".config").mkdir()
        rc = Path.home() / ".config/kwinrc"
        if rc.exists():
            shutil.copy(rc, self.home / ".config/kwinrc")
        self.state = self.home / ".local/state/ashlar/krohnkite-guard.json"

    def tearDown(self):
        self.tmp.cleanup()

    def guard(self, *args):
        env = dict(os.environ, HOME=str(self.home), XDG_CONFIG_HOME=str(self.home / ".config"))
        return subprocess.run([str(GUARD), "--quiet", *args], env=env, capture_output=True, text=True)

    def test_read_only_writes_no_state(self):
        r = self.guard("--read-only")
        self.assertIn(r.returncode, (0, 1, 2), r.stderr)
        self.assertIn("Krohnkite", r.stdout, r.stderr)  # a real report, not an argparse error
        self.assertFalse(self.state.exists(), "--read-only must not save the seen version")

    def test_normal_run_still_records_state(self):
        self.guard()
        self.assertTrue(self.state.exists())


if __name__ == "__main__":
    unittest.main()
