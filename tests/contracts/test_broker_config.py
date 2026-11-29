"""Mosquitto v1 broker files generated from the topic contract (IF-14)."""
import json
import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

from gateway.rover_v1 import broker_config as bc
from gateway.rover_v1.events import TOPICS


def acl_rules(text):
    rules, user = {}, None
    for line in text.splitlines():
        parts = line.split()
        if not parts or parts[0].startswith("#"):
            continue
        if parts[0] == "user":
            user = parts[1]
            rules[user] = []
        else:
            rules[user].append((parts[1], parts[2]))
    return rules


class AclTest(unittest.TestCase):
    def setUp(self):
        self.rules = acl_rules(bc.acl_text())

    def test_only_v1_users(self):
        self.assertEqual(set(self.rules), {bc.GATEWAY_USER, bc.OBSERVER_USER})

    def test_gateway_writes_exactly_the_contract_topics(self):
        self.assertEqual(sorted(self.rules[bc.GATEWAY_USER]), sorted(("write", t) for t in TOPICS))

    def test_observer_is_read_only_on_v1(self):
        self.assertEqual(self.rules[bc.OBSERVER_USER], [("read", "rover/v1/#")])

    def test_no_command_or_legacy_topic_and_no_wildcard_write(self):
        for user, rules in self.rules.items():
            for access, topic in rules:
                self.assertTrue(topic.startswith("rover/v1/"), topic)
                self.assertNotIn("command", topic)
                if access != "read":
                    self.assertNotIn("#", topic)
                    self.assertNotIn("+", topic)


class ConfTest(unittest.TestCase):
    def test_loopback_listener_authenticated(self):
        text = bc.broker_conf(Path("/etc/mosquitto/rover-v1.passwd"),
                              Path("/etc/mosquitto/rover-v1.acl"), port=1883)
        lines = [l for l in text.splitlines() if l and not l.startswith("#")]
        self.assertIn("listener 1883 127.0.0.1", lines)
        self.assertIn("allow_anonymous false", lines)
        self.assertIn("password_file /etc/mosquitto/rover-v1.passwd", lines)
        self.assertIn("acl_file /etc/mosquitto/rover-v1.acl", lines)
        self.assertEqual([l for l in lines if l.startswith("listener")], ["listener 1883 127.0.0.1"])


class FakeHasher:
    def __init__(self):
        self.seen = None

    def __call__(self, path):
        self.seen = Path(path).read_text()
        Path(path).write_text("".join(f"{line.split(':')[0]}:$7$hashed\n"
                                      for line in self.seen.splitlines()))


class WriteFilesTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.etc, self.home = self.root / "etc", self.root / "home"
        (self.etc / "conf.d").mkdir(parents=True)

    def run_write(self, **kw):
        hasher = FakeHasher()
        result = bc.write_broker_files(self.etc, self.home / ".config/rover-gateway",
                                       hash_passwords=hasher, **kw)
        return result, hasher

    def test_writes_conf_acl_hashed_passwords_and_private_profiles(self):
        result, hasher = self.run_write()
        self.assertTrue((self.etc / "conf.d/rover-v1.conf").exists())
        self.assertEqual((self.etc / "rover-v1.acl").read_text(), bc.acl_text())
        passwd = (self.etc / "rover-v1.passwd").read_text()
        self.assertNotIn(":" + result["profiles"]["gateway"]["password"], passwd)
        self.assertIn(f"{bc.GATEWAY_USER}:$7$hashed", passwd)
        for name, user in (("gateway", bc.GATEWAY_USER), ("observer", bc.OBSERVER_USER)):
            path = result["profile_paths"][name]
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            data = json.loads(path.read_text())
            self.assertEqual((data["host"], data["port"], data["username"]), ("127.0.0.1", 1883, user))
            self.assertGreaterEqual(len(data["password"]), 32)
        self.assertNotEqual(result["profiles"]["gateway"]["password"],
                            result["profiles"]["observer"]["password"])

    def test_refuses_to_overwrite_existing_files(self):
        self.run_write()
        with self.assertRaisesRegex(bc.BrokerConfigError, "exists"):
            self.run_write()

    def test_refuses_when_legacy_listener_config_present(self):
        (self.etc / "conf.d/rover-gateway.conf").write_text("listener 1883 127.0.0.1\n")
        with self.assertRaisesRegex(bc.BrokerConfigError, "legacy"):
            self.run_write()
        self.assertFalse((self.etc / "rover-v1.acl").exists())

    def test_failed_hashing_leaves_no_plaintext_and_no_files(self):
        def bad_hasher(path):
            pass  # leaves plaintext: must be detected
        with self.assertRaisesRegex(bc.BrokerConfigError, "hash"):
            bc.write_broker_files(self.etc, self.home / ".config/rover-gateway",
                                  hash_passwords=bad_hasher)
        self.assertFalse((self.etc / "rover-v1.passwd").exists())
        self.assertFalse((self.etc / "conf.d/rover-v1.conf").exists())
        self.assertFalse((self.home / ".config/rover-gateway/mqtt-v1.json").exists())

    def test_real_mosquitto_passwd_hashes_when_available(self):
        tool = shutil.which("mosquitto_passwd") or (
            "/opt/homebrew/bin/mosquitto_passwd"
            if os.path.exists("/opt/homebrew/bin/mosquitto_passwd") else None)
        if not tool:
            self.skipTest("mosquitto_passwd not installed (SKIPPED, not a pass)")
        result = bc.write_broker_files(self.etc, self.home / ".config/rover-gateway",
                                       hash_passwords=bc.mosquitto_passwd_hasher(tool))
        passwd = (self.etc / "rover-v1.passwd").read_text()
        self.assertIn(f"{bc.GATEWAY_USER}:$", passwd)
        self.assertNotIn(result["profiles"]["gateway"]["password"], passwd)


if __name__ == "__main__":
    unittest.main()
