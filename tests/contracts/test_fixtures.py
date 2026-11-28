"""Golden NDJSON fixtures shared by the Python codec and the C++ node codec.

valid/*.ndjson   : every line must decode and re-encode byte-identically.
invalid/*.ndjson : every line must be rejected (one case per line).
"""
import unittest
from pathlib import Path

from gateway.rover_v1.serial_contract import ContractError, decode_line, encode

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "shared/rover_v1/fixtures"


def lines(path):
    return [l for l in path.read_bytes().split(b"\n") if l and not l.startswith(b"#")]


class FixtureTests(unittest.TestCase):
    def test_fixture_sets_exist(self):
        for name in ("valid/node.ndjson", "valid/commands.ndjson",
                     "invalid/node.ndjson", "invalid/commands.ndjson"):
            with self.subTest(name=name):
                self.assertTrue((FIXTURES / name).is_file(), name)
                self.assertGreater(len(lines(FIXTURES / name)), 0, name)

    def test_valid_fixtures_are_canonical(self):
        for path in sorted((FIXTURES / "valid").glob("*.ndjson")):
            for i, line in enumerate(lines(path), 1):
                with self.subTest(file=path.name, line=i):
                    self.assertEqual(encode(decode_line(line)), line + b"\n")

    def test_invalid_fixtures_are_rejected(self):
        for path in sorted((FIXTURES / "invalid").glob("*.ndjson")):
            for i, line in enumerate(lines(path), 1):
                with self.subTest(file=path.name, line=i), self.assertRaises(ContractError):
                    decode_line(line)

    def test_command_fixtures_cover_every_command_type(self):
        from gateway.rover_v1.serial_contract import decode_line as d
        kinds = {d(l)["type"] for l in lines(FIXTURES / "valid/commands.ndjson")}
        self.assertEqual(kinds, {"arm", "drive", "stop"})
        kinds = {d(l)["type"] for l in lines(FIXTURES / "valid/node.ndjson")}
        self.assertEqual(kinds, {"hello", "telemetry", "status"})


if __name__ == "__main__":
    unittest.main()
