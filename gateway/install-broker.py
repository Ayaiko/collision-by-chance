#!/usr/bin/env python3
"""Configure a dedicated Mosquitto install for a single rover bench."""

import argparse
import grp
import ipaddress
import json
import os
import pwd
import secrets
import subprocess
import tempfile
from pathlib import Path

BROKER = Path('/etc/mosquitto')
CONFIG = BROKER / 'conf.d/rover-gateway.conf'
PASSWORD_FILE = BROKER / 'rover-gateway.passwd'
ACL_FILE = BROKER / 'rover-gateway.acl'
USERS = {'gateway': 'rover-gateway', 'esp32': 'rover-node'}
ACL = """user rover-gateway
topic write rover/control/command
topic read rover/control/status
topic read rover/device/heartbeat
topic read rover/node/#
topic readwrite rover/preview/manual

user rover-node
topic read rover/control/command
topic write rover/control/status
topic write rover/device/heartbeat
topic write rover/node/#
"""


def install_config(account, address):
    broker_group = grp.getgrnam('mosquitto').gr_gid
    private = Path(account.pw_dir) / '.config/rover-gateway'
    if CONFIG.exists() or any((BROKER / 'conf.d').glob('*.conf')):
        raise SystemExit('Existing Mosquitto configuration found; add the rover settings manually.')
    if private.exists() or PASSWORD_FILE.exists() or ACL_FILE.exists():
        raise SystemExit('Existing rover credentials or configuration found.')
    if private.parent.is_symlink() or (private.parent.exists()
                                        and private.parent.stat().st_uid != account.pw_uid):
        raise SystemExit('The .config directory must belong to the target account.')
    master = (BROKER / 'mosquitto.conf').read_text()
    if ('include_dir /etc/mosquitto/conf.d' not in master.splitlines()
            or any(line.split() and line.split()[0] in (
                'listener', 'port', 'allow_anonymous', 'password_file', 'acl_file',
                'plugin', 'per_listener_settings', 'include_dir')
                   for line in master.splitlines() if line != 'include_dir /etc/mosquitto/conf.d')):
        raise SystemExit('Mosquitto main configuration differs from the stock Debian setup.')

    accounts = {key: {'host': address if key == 'esp32' else '127.0.0.1',
                      'port': 1883, 'username': user, 'password': secrets.token_urlsafe(32)}
                for key, user in USERS.items()}
    listener = f'''allow_anonymous false
password_file {PASSWORD_FILE}
acl_file {ACL_FILE}
listener 1883 127.0.0.1
listener 1883 {address}
'''
    if not private.parent.exists():
        private.parent.mkdir(mode=0o700)
        os.chown(private.parent, account.pw_uid, account.pw_gid)
    private.mkdir(mode=0o700)
    # Root-only staging prevents plaintext credentials appearing in shell arguments.
    with tempfile.TemporaryDirectory(prefix='.rover-install-', dir=BROKER) as staging:
        password_stage = Path(staging) / 'passwords'
        password_stage.write_text(''.join(f"{row['username']}:{row['password']}\n"
                                          for row in accounts.values()))
        password_stage.chmod(0o600)
        subprocess.run(['mosquitto_passwd', '-U', str(password_stage)], check=True)
        if any(row['password'] in password_stage.read_text() for row in accounts.values()):
            raise RuntimeError('Mosquitto password hashing failed')
        os.chown(password_stage, 0, broker_group)
        password_stage.chmod(0o640)
        password_stage.rename(PASSWORD_FILE)

    ACL_FILE.write_text(ACL)
    os.chown(ACL_FILE, 0, broker_group)
    ACL_FILE.chmod(0o640)
    CONFIG.write_text(listener)
    CONFIG.chmod(0o644)
    try:
        subprocess.run(['systemctl', 'restart', 'mosquitto'], check=True)
        subprocess.run(['systemctl', 'is-active', '--quiet', 'mosquitto'], check=True)
    except subprocess.CalledProcessError:
        for file in (CONFIG, ACL_FILE, PASSWORD_FILE):
            file.unlink()
        subprocess.run(['systemctl', 'restart', 'mosquitto'], check=False)
        raise

    for name, data in accounts.items():
        with tempfile.NamedTemporaryFile('w', dir=private, delete=False) as output:
            json.dump(data, output)
            output.write('\n')
            os.fchown(output.fileno(), account.pw_uid, account.pw_gid)
        Path(output.name).rename(private / f'{name}.json')
    os.chown(private, account.pw_uid, account.pw_gid)
    print(f'Mosquitto listens on 127.0.0.1 and {address}; private profiles in {private}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--user', required=True, help='owner of the local MQTT client profiles')
    parser.add_argument('--lan-ip', required=True, type=ipaddress.IPv4Address)
    args = parser.parse_args()
    if os.geteuid() != 0:
        parser.error('run with sudo')
    if not args.lan_ip.is_private or args.lan_ip.is_loopback or args.lan_ip.is_unspecified:
        parser.error('--lan-ip must be the private address assigned to the Pi')
    install_config(pwd.getpwnam(args.user), str(args.lan_ip))


if __name__ == '__main__':
    main()
