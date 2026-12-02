"""ashlar-helper stays light: heavy modules load only for the calls that need them."""
import importlib.machinery
import importlib.util
import subprocess
import sys
import types
import unittest
from pathlib import Path

HELPER = Path(__file__).resolve().parents[1] / "ashlar-helper"
VENV_PY = Path.home() / ".local/share/ashlar/venv/bin/python"

LOAD = ("import importlib.machinery, importlib.util, sys\n"
        f"l = importlib.machinery.SourceFileLoader('helper', {str(HELPER)!r})\n"
        "m = importlib.util.module_from_spec(importlib.util.spec_from_loader('helper', l)); l.exec_module(m)\n")


def load():
    loader = importlib.machinery.SourceFileLoader("helper_t", str(HELPER))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    return module


class HelperFootprintTest(unittest.TestCase):
    def test_startup_does_not_import_keys_or_zen(self):
        out = subprocess.run([sys.executable, "-c", LOAD + "print(sorted(x for x in ('ashlar_keys', "
                              "'ashlar_zen', 'configparser', 'pathlib', 'json', 'subprocess') if x in sys.modules))"],
                             capture_output=True, text=True, check=True).stdout
        self.assertEqual(out.strip(), "[]")

    @unittest.skipUnless(VENV_PY.exists(), "needs the helper venv")
    def test_runs_without_site_and_still_finds_jeepney(self):
        """The shebang uses -I -S (no site import); jeepney must come from the venv anyway."""
        first = HELPER.read_text().splitlines()[0]
        prefix = "#!/usr/bin/env -S ${HOME}/.local/share/ashlar/venv/bin/python -"
        self.assertTrue(first.startswith(prefix), first)
        flags = first.split()[3:]
        out = subprocess.run([str(VENV_PY), *flags, "-c", LOAD + "import jeepney; print('ok')"],
                             capture_output=True, text=True)
        self.assertEqual(out.stdout.strip(), "ok", out.stderr)

    def test_zen_call_imports_zen_on_demand(self):
        m = load()
        fake = types.ModuleType("ashlar_zen")
        fake.set_all = lambda on: f"set_all({on})"
        saved = sys.modules.get("ashlar_zen")
        sys.modules["ashlar_zen"] = fake
        try:
            self.assertEqual(m.METHODS["ZenOff"][1](), ("set_all(False)",))
        finally:
            if saved is None:
                sys.modules.pop("ashlar_zen", None)
            else:
                sys.modules["ashlar_zen"] = saved

    def test_unit_of_pid_still_works_without_heavy_imports(self):
        m = load()
        self.assertEqual(m.METHODS["UnitOfPid"][1](-1), ("",))


if __name__ == "__main__":
    unittest.main()
