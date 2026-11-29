#!/usr/bin/env python3
"""Configure Mosquitto for the rover v1 event bus (run on the Raspberry Pi with sudo).

Writes, never overwriting:
  <etc>/conf.d/rover-v1.conf   loopback-only authenticated listener
  <etc>/rover-v1.acl           generated from shared/rover_v1/mqtt-topics.json
  <etc>/rover-v1.passwd        hashed with mosquitto_passwd -U (no secrets in argv)
  ~<user>/.config/rover-gateway/mqtt-v1.json, mqtt-v1-observer.json   (mode 600)

  sudo python3 scripts/setup-mosquitto-v1.py --user <pi-user> --dry-run
  sudo python3 scripts/setup-mosquitto-v1.py --user <pi-user>
  sudo systemctl restart mosquitto

Refuses while the legacy Wi-Fi bench config (conf.d/rover-gateway.conf from
gateway/install-broker.py) exists, because both listen on port 1883. The legacy
installer and its files are not modified.
"""
import argparse
import grp
import os
import pwd
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from gateway.rover_v1 import broker_config as bc  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--user", default=os.environ.get("SUDO_USER") or pwd.getpwuid(os.getuid()).pw_name,
                        help="account that runs the gateway (owns the client profiles)")
    parser.add_argument("--etc", type=Path, default=Path("/etc/mosquitto"))
    parser.add_argument("--port", type=int, default=1883)
    parser.add_argument("--mosquitto-passwd", default=shutil.which("mosquitto_passwd") or "mosquitto_passwd")
    parser.add_argument("--dry-run", action="store_true", help="print the generated conf and ACL only")
    args = parser.parse_args()

    if args.dry_run:
        print(f"--- {args.etc / bc.CONF_NAME}")
        print(bc.broker_conf(args.etc / bc.PASSWD_NAME, args.etc / bc.ACL_NAME, port=args.port))
        print(f"--- {args.etc / bc.ACL_NAME}")
        print(bc.acl_text())
        return 0

    account = pwd.getpwnam(args.user)
    config_dir = Path(account.pw_dir) / ".config"
    profile_dir = config_dir / "rover-gateway"
    if not config_dir.exists():  # under sudo, never leave the user's ~/.config owned by root
        config_dir.mkdir(mode=0o700)
        if os.geteuid() == 0:
            os.chown(config_dir, account.pw_uid, account.pw_gid)
    try:
        result = bc.write_broker_files(args.etc, profile_dir, port=args.port,
                                       hash_passwords=bc.mosquitto_passwd_hasher(args.mosquitto_passwd))
    except bc.BrokerConfigError as exc:
        print(f"FAILED: {exc}", file=sys.stderr)
        return 1

    if os.geteuid() == 0:
        try:
            broker_gid = grp.getgrnam("mosquitto").gr_gid
        except KeyError:
            broker_gid = None
        for path in (result["passwd"], result["acl"]):
            if broker_gid is not None:
                os.chown(path, 0, broker_gid)
            os.chmod(path, 0o640)
        os.chmod(result["conf"], 0o644)
        for path in (profile_dir, *result["profile_paths"].values()):
            os.chown(path, account.pw_uid, account.pw_gid)

    print(f"Wrote {result['conf']}, {result['acl']}, {result['passwd']}")
    print(f"Client profiles (mode 600): {', '.join(str(p) for p in result['profile_paths'].values())}")
    print("Passwords were not printed. Next: sudo systemctl restart mosquitto")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
