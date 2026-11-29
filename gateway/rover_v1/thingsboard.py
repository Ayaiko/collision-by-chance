"""ThingsBoard Cloud: one-time device provisioning and the telemetry sender.

Observation only. Provisioning uses a *user* API key (header
`X-Authorization: ApiKey <key>`, ThingsBoard >= 4.3) supplied at run time and
never stored. It creates/reuses devices rover01 and gateway01 and saves their
*device* access tokens to a private file outside the repository. The sender
then posts telemetry with device tokens only. No RPC, no command handling.

HTTP is injected as `http(method, url, headers, body) -> (status, bytes)` so the
logic is testable without network; `urllib_http` is the real implementation.
"""
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from .cloud_sync import PermanentSendError, thingsboard_payload

DEVICES = (
    {"name": "rover01", "type": "rover-node",
     "label": "ESP32 sensor node (via Pi serial bridge)"},
    {"name": "gateway01", "type": "rover-gateway",
     "label": "Raspberry Pi gateway: BMP280, IR, AI, mission"},
)
DEFAULT_CREDENTIALS_PATH = Path.home() / ".config/rover-gateway/thingsboard.json"
LOCAL_HOSTS = ("localhost", "127.0.0.1", "[::1]")


class ProvisionError(RuntimeError):
    pass


def check_base_url(url):
    parsed = urllib.parse.urlsplit(url.strip())
    host = parsed.hostname or ""
    local = host in ("localhost", "127.0.0.1", "::1") or host.endswith(".localhost")
    if parsed.scheme not in ("https", "http") or not host:
        raise ProvisionError("base_url_must_be_http_or_https_with_host")
    if parsed.scheme == "http" and not local:
        raise ProvisionError("https_required_for_remote_thingsboard")
    return f"{parsed.scheme}://{parsed.netloc}{parsed.path.rstrip('/')}"


def urllib_http(method, url, headers, body=None, timeout=15):
    req = urllib.request.Request(url, data=body.encode() if isinstance(body, str) else body,
                                 method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (URL validated)
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()
    except urllib.error.URLError as exc:
        raise OSError(f"network_error:{exc.reason}") from None


def _call(http, method, url, api_key, payload=None):
    headers = {"Accept": "application/json", "X-Authorization": f"ApiKey {api_key}"}
    body = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(payload)
    status, data = http(method, url, headers, body)
    return status, data


def _ok(status, data, what):
    if not 200 <= status < 300:
        detail = ""
        try:
            detail = json.loads(data or b"{}").get("message", "")
        except (ValueError, AttributeError):
            pass
        raise ProvisionError(f"{what}_failed_http_{status}{': ' + detail if detail else ''}")
    return json.loads(data) if data else None


def provision(base_url, api_key, http, *, dry_run=False):
    base = check_base_url(base_url)
    if not api_key:
        raise ProvisionError("api_key_required")
    result = {"url": base, "devices": {}}
    for spec in DEVICES:
        name = spec["name"]
        q = urllib.parse.quote(name)
        status, data = _call(http, "GET", f"{base}/api/tenant/devices?deviceName={q}", api_key)
        if status == 404:
            if dry_run:
                result["devices"][name] = {"action": "would_create"}
                continue
            status, data = _call(http, "POST", f"{base}/api/device", api_key, dict(spec))
            device, action = _ok(status, data, f"create_{name}"), "created"
        else:
            device, action = _ok(status, data, f"lookup_{name}"), "existing"
        device_id = device["id"]["id"]
        entry = {"action": action if not dry_run else "exists", "id": device_id}
        if not dry_run:
            status, data = _call(http, "GET", f"{base}/api/device/{device_id}/credentials", api_key)
            creds = _ok(status, data, f"credentials_{name}")
            if creds.get("credentialsType") != "ACCESS_TOKEN":
                raise ProvisionError(f"{name}_uses_{creds.get('credentialsType')}_not_access_token")
            entry["access_token"] = creds["credentialsId"]
        result["devices"][name] = entry
    return result


def write_credentials(path, result):
    """Write device tokens (never the user API key) with owner-only permissions."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"url": result["url"],
                   "devices": {n: {k: v for k, v in d.items() if k in ("id", "access_token")}
                               for n, d in result["devices"].items()}}, f, indent=2)
    os.chmod(path, 0o600)
    return path


def load_credentials(path=DEFAULT_CREDENTIALS_PATH):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return data["url"], {n: d["access_token"] for n, d in data["devices"].items()}


class ThingsBoardHttpSender:
    """CloudSync sender: POST /api/v1/<device-token>/telemetry. Raises OSError on failure."""

    def __init__(self, base_url, tokens, http=urllib_http):
        self.base, self.tokens, self.http = check_base_url(base_url), dict(tokens), http

    def __call__(self, device_id, batch):
        token = self.tokens.get(device_id)
        if not token:
            raise OSError(f"no_token_for_{device_id}")
        status, _ = self.http("POST", f"{self.base}/api/v1/{urllib.parse.quote(token)}/telemetry",
                              {"Content-Type": "application/json"},
                              json.dumps(thingsboard_payload(batch)))
        if status in (400, 413):  # this payload itself is unacceptable: retrying cannot help
            raise PermanentSendError(f"telemetry_http_{status}")
        if not 200 <= status < 300:
            raise OSError(f"telemetry_http_{status}")
