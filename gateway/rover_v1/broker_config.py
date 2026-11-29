"""Mosquitto configuration for the rover v1 event bus (IF-14).

Generated from shared/rover_v1/mqtt-topics.json so the ACL cannot drift from
the contract: the gateway user may *write* exactly the v1 topics, the observer
user may only *read* rover/v1/#. There is no command topic and no legacy
rover/... topic. The listener is loopback-only and authenticated.

The legacy Wi-Fi bench installer (gateway/install-broker.py) is left
untouched; both cannot listen on the same port, so v1 refuses to install while
the legacy conf.d/rover-gateway.conf exists.
"""
import json
import os
import secrets
import subprocess
import tempfile
from pathlib import Path

from .events import TOPICS

GATEWAY_USER = "rover-gateway-v1"
OBSERVER_USER = "rover-observer-v1"
CONF_NAME, PASSWD_NAME, ACL_NAME = "conf.d/rover-v1.conf", "rover-v1.passwd", "rover-v1.acl"
LEGACY_CONF = "conf.d/rover-gateway.conf"
PROFILE_NAMES = {"gateway": "mqtt-v1.json", "observer": "mqtt-v1-observer.json"}


class BrokerConfigError(RuntimeError):
    pass


def acl_text():
    lines = ["# rover v1 ACL - generated from shared/rover_v1/mqtt-topics.json; do not edit by hand",
             f"user {GATEWAY_USER}"]
    lines += [f"topic write {t}" for t in TOPICS]
    lines += ["", f"user {OBSERVER_USER}", "topic read rover/v1/#", ""]
    return "\n".join(lines)


def broker_conf(passwd_path, acl_path, *, port=1883, extra=()):
    lines = ["# rover v1 event bus - loopback only, authenticated (generated)",
             f"listener {port} 127.0.0.1",
             "allow_anonymous false",
             f"password_file {passwd_path}",
             f"acl_file {acl_path}",
             *extra, ""]
    return "\n".join(lines)


def mosquitto_passwd_hasher(tool="mosquitto_passwd"):
    """Hash a plaintext `user:password` file in place (no secrets in argv)."""
    def hasher(path):
        subprocess.run([tool, "-U", str(path)], check=True, capture_output=True)
    return hasher


def _write_private(path, data):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
        f.write("\n")


def write_broker_files(etc_dir, profile_dir, *, hash_passwords, port=1883, conf_extra=()):
    """Write conf/ACL/password file under etc_dir and client profiles under profile_dir.

    Never overwrites. Returns plaintext profiles only to the caller (for tests and
    the E2E harness); they are stored on disk with mode 600 outside the repository.
    """
    etc_dir, profile_dir = Path(etc_dir), Path(profile_dir)
    conf, passwd, acl = etc_dir / CONF_NAME, etc_dir / PASSWD_NAME, etc_dir / ACL_NAME
    profile_paths = {k: profile_dir / v for k, v in PROFILE_NAMES.items()}
    if (etc_dir / LEGACY_CONF).exists():
        raise BrokerConfigError(f"legacy_listener_present:{etc_dir / LEGACY_CONF} "
                                "(remove the Wi-Fi bench config first; both use the same port)")
    for path in (conf, passwd, acl, *profile_paths.values()):
        if path.exists():
            raise BrokerConfigError(f"exists:{path}")

    profiles = {name: {"host": "127.0.0.1", "port": port, "username": user,
                       "password": secrets.token_urlsafe(32)}
                for name, user in (("gateway", GATEWAY_USER), ("observer", OBSERVER_USER))}
    conf.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".rover-v1-", dir=etc_dir) as staging:
        stage = Path(staging) / "passwd"
        fd = os.open(stage, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write("".join(f"{p['username']}:{p['password']}\n" for p in profiles.values()))
        hash_passwords(stage)
        hashed = stage.read_text(encoding="utf-8")
        if any(p["password"] in hashed for p in profiles.values()) or not hashed.strip():
            raise BrokerConfigError("password_hash_failed")
        os.replace(stage, passwd)
    acl.write_text(acl_text(), encoding="utf-8")
    conf.write_text(broker_conf(passwd, acl, port=port, extra=conf_extra), encoding="utf-8")
    for name, path in profile_paths.items():
        _write_private(path, profiles[name])
    return {"conf": conf, "passwd": passwd, "acl": acl, "profiles": profiles,
            "profile_paths": profile_paths}
