"""ThingsBoard dashboard: contract with rover/v1 topics and provisioning behaviour."""
import json
import unittest
from pathlib import Path

from gateway.rover_v1 import tb_dashboard as d
from gateway.rover_v1.cloud_map import cloud_keys
from gateway.rover_v1.thingsboard import DEVICES, ProvisionError

ROOT = Path(__file__).resolve().parents[2]
TOPICS = json.loads((ROOT / "shared/rover_v1/mqtt-topics.json").read_text())["topics"]
EXPORTED = ROOT / "shared/rover_v1/thingsboard/rover-dashboard.json"
COMMON = {"simulated"}


def device_keys(device):
    """ThingsBoard keys a device receives (after cloud_map renaming) -> producing topics."""
    keys = {}
    for topic in TOPICS:
        if d.DEVICE_TOPICS[topic] == device:
            for key in set(cloud_keys(topic)) - COMMON:
                keys.setdefault(key, set()).add(topic)
    return keys


def widgets(dash):
    return dash["configuration"]["widgets"]


def used_keys(widget):
    return [k["name"] for ds in widget["config"]["datasources"] for k in ds["dataKeys"]]


def alias_device_type(dash, widget):
    alias_id = widget["config"]["datasources"][0]["entityAliasId"]
    return dash["configuration"]["entityAliases"][alias_id]["filter"]["deviceTypes"]


class TopicRoutingTest(unittest.TestCase):
    def test_every_topic_is_routed_to_a_provisioned_device(self):
        self.assertEqual(set(d.DEVICE_TOPICS), set(TOPICS))
        self.assertEqual(set(d.DEVICE_TOPICS.values()), {s["name"] for s in DEVICES})


class DashboardContractTest(unittest.TestCase):
    def setUp(self):
        self.dash = d.build_dashboard()

    def test_build_is_deterministic(self):
        self.assertEqual(json.dumps(self.dash, sort_keys=True),
                         json.dumps(d.build_dashboard(), sort_keys=True))

    def test_widgets_use_only_known_widget_types(self):
        fqns = {w["typeFullFqn"] for w in widgets(self.dash).values()}
        self.assertLessEqual(fqns, {"system.time_series_chart", "system.cards.entities_table",
                                    "system.cards.timeseries_table"})

    def test_every_key_exists_on_its_device_and_is_unambiguous(self):
        type_to_device = {s["type"]: s["name"] for s in DEVICES}
        for wid, w in widgets(self.dash).items():
            (dev_type,) = alias_device_type(self.dash, w)
            device = type_to_device[dev_type]
            keys = device_keys(device)
            for key in used_keys(w):
                with self.subTest(widget=w["config"]["title"], key=key):
                    self.assertTrue(key in keys or key in COMMON, f"{key} not sent by {device}")
                    if key in keys:
                        # One flat key space per device: a key from two topics is ambiguous.
                        self.assertEqual(len(keys[key]), 1, f"{key} ambiguous on {device}")

    def test_aliases_match_provisioned_device_types(self):
        types = {s["type"] for s in DEVICES}
        for alias in self.dash["configuration"]["entityAliases"].values():
            self.assertEqual(alias["filter"]["type"], "deviceType")
            self.assertLessEqual(set(alias["filter"]["deviceTypes"]), types)

    def test_layout_references_every_widget_exactly(self):
        layout = self.dash["configuration"]["states"]["default"]["layouts"]["main"]["widgets"]
        self.assertEqual(set(layout), set(widgets(self.dash)))
        for wid, pos in layout.items():
            self.assertLessEqual(pos["col"] + pos["sizeX"], 24)

    def test_sensor_validity_visible(self):
        keys = {k for w in widgets(self.dash).values() for k in used_keys(w)}
        self.assertLessEqual({"distance_valid", "motion_valid", "obstacle_valid",
                              "environment_valid", "detection_valid"}, keys)

    def test_simulated_flag_is_visible_on_both_devices(self):
        tables = [w for w in widgets(self.dash).values()
                  if w["typeFullFqn"] == "system.cards.entities_table"]
        self.assertEqual(len(tables), 2)
        for w in tables:
            self.assertIn("simulated", used_keys(w))

    def test_dashboard_holds_no_secrets_or_controls(self):
        text = json.dumps(self.dash).lower()
        for banned in ("access_token", "apikey", "x-authorization", "rpc", "update_multiple_attributes"):
            self.assertNotIn(banned, text)

    def test_exported_file_matches_builder(self):
        self.assertEqual(json.loads(EXPORTED.read_text(encoding="utf-8")), self.dash,
                         "regenerate: python3 scripts/setup-thingsboard.py --export-dashboard "
                         "shared/rover_v1/thingsboard/rover-dashboard.json")


class FakeHttp:
    def __init__(self, existing_titles=(), fail_post=False):
        self.existing, self.fail_post, self.calls = list(existing_titles), fail_post, []

    def __call__(self, method, url, headers, body=None):
        self.calls.append((method, url, headers, body))
        if method == "GET" and "/api/tenant/dashboards" in url:
            data = [{"id": {"id": f"dash-{i}"}, "title": t} for i, t in enumerate(self.existing)]
            return 200, json.dumps({"data": data, "hasNext": False}).encode()
        if method == "POST" and url.endswith("/api/dashboard"):
            if self.fail_post:
                return 400, b'{"message":"bad dashboard"}'
            return 200, json.dumps({"id": {"id": "new-dash"}, **json.loads(body)}).encode()
        return 404, b""


class CreateDashboardTest(unittest.TestCase):
    URL = "https://tb.example"

    def test_creates_when_absent(self):
        http = FakeHttp()
        result = d.create_dashboard(self.URL, "k", http, d.build_dashboard())
        self.assertEqual(result, {"action": "created", "id": "new-dash", "title": d.TITLE})
        method, url, headers, body = http.calls[-1]
        self.assertEqual((method, url), ("POST", f"{self.URL}/api/dashboard"))
        self.assertEqual(headers["X-Authorization"], "ApiKey k")
        self.assertEqual(json.loads(body)["title"], d.TITLE)

    def test_existing_title_is_left_untouched(self):
        http = FakeHttp(existing_titles=[d.TITLE + " copy", d.TITLE])
        result = d.create_dashboard(self.URL, "k", http, d.build_dashboard())
        self.assertEqual(result, {"action": "existing", "id": "dash-1", "title": d.TITLE})
        self.assertFalse([c for c in http.calls if c[0] == "POST"])

    def test_dry_run_never_posts(self):
        http = FakeHttp()
        result = d.create_dashboard(self.URL, "k", http, d.build_dashboard(), dry_run=True)
        self.assertEqual(result["action"], "would_create")
        self.assertFalse([c for c in http.calls if c[0] == "POST"])

    def test_http_error_is_reported(self):
        with self.assertRaisesRegex(ProvisionError, "create_dashboard_failed_http_400: bad dashboard"):
            d.create_dashboard(self.URL, "k", FakeHttp(fail_post=True), d.build_dashboard())

    def test_remote_http_url_and_missing_key_rejected(self):
        with self.assertRaises(ProvisionError):
            d.create_dashboard("http://tb.example", "k", FakeHttp(), d.build_dashboard())
        with self.assertRaises(ProvisionError):
            d.create_dashboard(self.URL, "", FakeHttp(), d.build_dashboard())


if __name__ == "__main__":
    unittest.main()
