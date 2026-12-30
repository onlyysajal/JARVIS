"""Real unit tests verifying exact click coordinate mapping & DPI bounds."""

from __future__ import annotations

import unittest
from actions.computer_control import _clamp_to_monitor, _parse_normalized_box_or_point


class ClickCoordinateAccuracyTests(unittest.TestCase):
    def test_box_2d_center_maps_to_exact_1366x768_pixels(self):
        # Center of screen: [400, 400, 600, 600] -> (683, 384)
        pt = _parse_normalized_box_or_point('{"box_2d": [400, 400, 600, 600]}', 0, 0, 1366, 768)
        self.assertEqual(pt, (683, 384))

        # Top-right button: [0, 900, 100, 1000] -> (1298, 38)
        pt2 = _parse_normalized_box_or_point('```json\n{"box_2d": [0, 900, 100, 1000]}\n```', 0, 0, 1366, 768)
        self.assertEqual(pt2, (1298, 38))

    def test_multi_monitor_offset_applied(self):
        # Secondary monitor starting at x=1920, y=0
        pt = _parse_normalized_box_or_point('{"box_2d": [500, 500, 500, 500]}', 1920, 0, 1920, 1080)
        self.assertEqual(pt, (2880, 540))

    def test_fallback_plain_normalized_pair_not_raw_wrong_pixel(self):
        # "500,500" must map to (683, 384), NOT (500, 500)!
        pt = _parse_normalized_box_or_point("500,500", 0, 0, 1366, 768)
        self.assertEqual(pt, (683, 384))

    def test_not_found_and_clamping(self):
        self.assertIsNone(_parse_normalized_box_or_point("NOT_FOUND", 0, 0, 1366, 768))
        self.assertEqual(_clamp_to_monitor(-50, 9999, 0, 0, 1366, 768), (1, 766))


if __name__ == "__main__":
    unittest.main()
