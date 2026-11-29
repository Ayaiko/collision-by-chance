"""ThingsBoard provisioning and telemetry sender against a fake HTTP layer.
No network, no real credentials."""
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

from gateway.rover_v1.thingsboard import (DEVICES, ProvisionError, ThingsBoardHttpSender,
                                          check_base_url, provision, write_credentials)

KEY = "tb_test_fake_key"


class FakeHttp:
    """Records requests; serves a tiny in-memory ThingsBoard."""

    def __init__(self, existing=()):
        self.requests = []
        self.devices = {name: {"id": {"id": f"id-{name}", "entityType": "DEVICE"}, "name": name}
                        for name in existing}
        self.fail = None

    def __call__(self, method, url, headers, body=None):
        self.requests.append({"method": method, "url": url, "headers": dict(headers),
                              "body": json.loads(body) if body else None})
        if self.fail:
            return self.fail, b'{"message":"denied"}'
        path = url.split("://", 1)[1].split("/", 1)[1]
        if method == "GET" and path.startswith("api/tenant/devices?deviceName="):
            name = path.split("=", 1)[1]
            if name in self.devices:
                return 200, json.dumps(self.devices[name]).encode()
            return 404, b'{"message":"not found"}'
        if method == "POST" and path == "api/device":
            dev = json.loads(body)
            dev["id"] = {"id": f"id-{dev['name']}", "entityType": "DEVICE"}
            self.devices[dev["name"]] = dev
            return 200, json.dumps(dev).encode()
        if method == "GET" and path.startswith("api/device/") and path.endswith("/credentials"):
            dev_id = path.split("/")[2]
            return 200, json.dumps({"credentialsType": "ACCESS_TOKEN",
                                    "credentialsId": f"token-{dev_id}"}).encode()
        if method == "POST" and path.startswith("api/v1/") and path.endswith("/telemetry"):
            return 200, b""
        return 500, b"unexpected"


class ProvisionTests(unittest.TestCase):
    def test_creates_missing_devices_and_reads_tokens(self):
        http = FakeHttp()
        result = provision("https://tb.example.com", KEY, http)
        self.assertEqual(set(result["devices"]), {"rover01", "gateway01"})
        self.assertEqual(result["devices"]["rover01"]["access_token"], "token-id-rover01")
        created = [r["body"]["name"] for r in http.requests if r["method"] == "POST"]
        self.assertEqual(sorted(created), ["gateway01", "rover01"])
        for r in http.requests:
            self.assertEqual(r["headers"]["X-Authorization"], f"ApiKey {KEY}")

    def test_reuses_existing_devices(self):
        http = FakeHttp(existing=("rover01", "gateway01"))
        provision("https://tb.example.com", KEY, http)
        self.assertFalse(any(r["method"] == "POST" for r in http.requests))

    def test_dry_run_sends_nothing_that_changes_state(self):
        http = FakeHttp()
        result = provision("https://tb.example.com", KEY, http, dry_run=True)
        self.assertTrue(all(r["method"] == "GET" for r in http.requests))
        self.assertEqual(result["devices"]["rover01"]["action"], "would_create")
        self.assertNotIn("access_token", result["devices"]["rover01"])

    def test_http_errors_are_reported_without_leaking_key(self):
        http = FakeHttp()
        http.fail = 401
        with self.assertRaises(ProvisionError) as ctx:
            provision("https://tb.example.com", KEY, http)
        self.assertNotIn(KEY, str(ctx.exception))
        self.assertIn("401", str(ctx.exception))

    def test_base_url_must_be_https_except_localhost(self):
        self.assertEqual(check_base_url("https://thingsboard.cloud/"), "https://thingsboard.cloud")
        self.assertEqual(check_base_url("http://localhost:8080"), "http://localhost:8080")
        for bad in ("http://thingsboard.cloud", "ftp://x", "thingsboard.cloud", "https://"):
            with self.subTest(bad=bad), self.assertRaises(ProvisionError):
                check_base_url(bad)

    def test_device_definitions(self):
        self.assertEqual([d["name"] for d in DEVICES], ["rover01", "gateway01"])

    def test_credentials_file_is_private_and_has_no_api_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sub" / "thingsboard.json"
            write_credentials(path, {"url": "https://tb.example.com",
                                     "devices": {"rover01": {"access_token": "t1"}}})
            mode = stat.S_IMODE(os.stat(path).st_mode)
            self.assertEqual(mode, 0o600)
            text = path.read_text()
            self.assertNotIn(KEY, text)
            self.assertEqual(json.loads(text)["devices"]["rover01"]["access_token"], "t1")


class SenderTests(unittest.TestCase):
    def test_posts_batch_to_device_token_endpoint(self):
        http = FakeHttp()
        sender = ThingsBoardHttpSender("https://tb.example.com", {"rover01": "tok1"}, http)
        sender("rover01", [{"event_id": "e1", "utc_ms": 1700000000000,
                            "values": {"distance_mm": 800, "valid": True}}])
        req = http.requests[-1]
        self.assertEqual((req["method"], req["url"]),
                         ("POST", "https://tb.example.com/api/v1/tok1/telemetry"))
        self.assertEqual(req["body"], [{"ts": 1700000000000, "values": {"distance_mm": 800, "valid": True}}])
        self.assertNotIn("X-Authorization", req["headers"])  # device token only, no user key

    def test_unknown_device_or_http_error_raises(self):
        http = FakeHttp()
        sender = ThingsBoardHttpSender("https://tb.example.com", {"rover01": "tok1"}, http)
        with self.assertRaises(OSError):
            sender("gateway01", [])
        http.fail = 503
        with self.assertRaises(OSError):
            sender("rover01", [{"event_id": "e", "utc_ms": 1, "values": {}}])

class SenderErrorClassTest(unittest.TestCase):
    def test_payload_rejection_is_permanent_server_errors_are_retryable(self):
        from gateway.rover_v1.cloud_sync import PermanentSendError
        from gateway.rover_v1.thingsboard import ThingsBoardHttpSender
        batch = [{"event_id": "e", "utc_ms": 1, "values": {"x": 1}}]
        for status in (400, 413):
            s = ThingsBoardHttpSender("https://tb.example", {"rover01": "t"},
                                      http=lambda *a, st=status: (st, b""))
            with self.assertRaises(PermanentSendError):
                s("rover01", batch)
        for status in (401, 429, 500, 503):
            s = ThingsBoardHttpSender("https://tb.example", {"rover01": "t"},
                                      http=lambda *a, st=status: (st, b""))
            with self.assertRaises(OSError) as ctx:
                s("rover01", batch)
            self.assertNotIsInstance(ctx.exception, PermanentSendError)


if __name__ == "__main__":
    unittest.main()
