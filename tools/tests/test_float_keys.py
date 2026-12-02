import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ashlar_keys import describe

class FloatToolsKeysTest(unittest.TestCase):
    def test_centre_is_in_windows_group(self):
        self.assertEqual(describe('kwin', 'FloatCenter', 'Tiling: Centre Floating Window'),
                         ('Windows', 'Centre floating window'))

    def test_cycle_sizes_are_in_windows_group(self):
        self.assertEqual(describe('kwin', 'FloatCycleSize', 'Tiling: Cycle Floating Window Size'),
                         ('Windows', 'Floating window: next size'))
        self.assertEqual(describe('kwin', 'FloatCycleSizeBack', 'Tiling: Cycle Floating Window Size Backwards'),
                         ('Windows', 'Floating window: previous size'))

if __name__ == '__main__':
    unittest.main()
