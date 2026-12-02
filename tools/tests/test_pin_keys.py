import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ashlar_keys import describe

class PinKeysTest(unittest.TestCase):
    def test_pin_is_in_windows_group(self):
        self.assertEqual(describe('kwin', 'PinWindow', 'Tiling: Pin / Unpin Window'),
                         ('Windows', 'Pin / unpin window'))

if __name__ == '__main__':
    unittest.main()
