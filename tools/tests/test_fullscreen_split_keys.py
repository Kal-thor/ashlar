import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ashlar_keys import describe


class FullscreenAndSplitKeysTest(unittest.TestCase):
    def test_fullscreen_and_fill_are_in_windows_group(self):
        self.assertEqual(describe('kwin', 'FullscreenToggle', 'Fullscreen: toggle (Hyprland fullscreen 0)'),
                         ('Windows', 'Fullscreen'))
        self.assertEqual(describe('kwin', 'FillToggle', 'Fill the screen, keep gaps and panel'),
                         ('Windows', 'Fill the screen (keeps gaps and panel, stays tiled)'))

    def test_preselect_labels_end_in_a_direction(self):
        for d in ('Left', 'Right', 'Up', 'Down'):
            self.assertEqual(describe('kwin', f'Preselect{d}', ''),
                             ('Tiling layouts', f'Dwindle: next window opens {d}'))

    def test_togglesplit_is_named_like_hyprland(self):
        self.assertEqual(describe('kwin', 'KrohnkiteRotatePart', 'Krohnkite: Rotate Part'),
                         ('Tiling layouts', 'Dwindle: toggle split direction (togglesplit)'))


class DoctorKnowsTheFeatureTest(unittest.TestCase):
    def test_scripts_and_shortcuts_are_expected(self):
        import ashlar_doctor as doc
        self.assertIn('ashlar-fullscreen-fill', doc.SCRIPTS)
        self.assertIn('ashlar-dwindle-splits', doc.SCRIPTS)
        want = {('kwin', 'FullscreenToggle', 'Meta+Shift+F', 'ashlar-fullscreen-fill'),
                ('kwin', 'FillToggle', 'Meta+F', 'ashlar-fullscreen-fill'),
                ('kwin', 'KrohnkiteRotatePart', 'Meta+J', 'krohnkite'),
                ('kwin', 'PreselectLeft', 'Meta+Ctrl+Shift+H', 'ashlar-dwindle-splits'),
                ('kwin', 'PreselectDown', 'Meta+Ctrl+Shift+J', 'ashlar-dwindle-splits'),
                ('kwin', 'PreselectUp', 'Meta+Ctrl+Shift+K', 'ashlar-dwindle-splits'),
                ('kwin', 'PreselectRight', 'Meta+Ctrl+Shift+L', 'ashlar-dwindle-splits')}
        self.assertLessEqual(want, set(doc.EXPECTED_SHORTCUTS))


if __name__ == '__main__':
    unittest.main()
