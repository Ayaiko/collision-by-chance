import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "sim"))
from bottle_scene import OBJECTS, Object, render
from speech import command_supported
from vision import red_bottles


class VoiceTests(unittest.TestCase):
    def test_strict_thai_command(self):
        self.assertTrue(command_supported("ไปที่ ขวดสีแดงครับ"))
        for other in ("อย่าไปที่ขวดสีแดง", "ไปที่ขวดสีน้ำเงิน", "ขวดสีแดง", ""):
            self.assertFalse(command_supported(other))

    def frame(self, objects):
        return b"P6\n160 100\n255\n" + render(.85, 1.6, 0, objects)

    def test_red_bottle_is_distinct_from_red_box_and_blue_bottle(self):
        targets = red_bottles(self.frame(OBJECTS))
        self.assertEqual(len(targets), 1)
        self.assertGreater(targets[0].horizontal_offset, 0)
        self.assertEqual(red_bottles(self.frame(OBJECTS[1:])), [])

    def test_two_valid_red_bottles_remain_ambiguous(self):
        original = OBJECTS[0]
        other = Object(3.0, 1.1, original.radius, original.height, original.kind, original.color)
        self.assertEqual(len(red_bottles(self.frame((original, other)))), 2)
