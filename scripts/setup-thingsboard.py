#!/usr/bin/env python3
"""Provision ThingsBoard devices rover01 and gateway01 for the rover (run by a person).

The user API key is read from $TB_API_KEY or a hidden prompt. It is never printed,
logged or written to disk. Device access tokens are saved with mode 0600 to
~/.config/rover-gateway/thingsboard.json (outside Git) unless --out is given.

  python3 scripts/setup-thingsboard.py --url https://thingsboard.cloud --dry-run
  python3 scripts/setup-thingsboard.py --url https://thingsboard.cloud
  python3 scripts/setup-thingsboard.py --url https://thingsboard.cloud --smoke

--smoke posts one telemetry point per device, labelled simulated=true and
setup_check=true, so the dashboard can be checked before real hardware exists.

  python3 scripts/setup-thingsboard.py --url https://thingsboard.cloud --dashboard
  python3 scripts/setup-thingsboard.py --export-dashboard rover-dashboard.json

--dashboard creates the "Rover v1 - observation" dashboard (never overwrites one
with the same title) and does not touch devices or tokens. --export-dashboard
writes the dashboard JSON for Dashboards -> + -> Import dashboard; no key needed.
Revoke the API key after provisioning; the gateway only needs device tokens.
"""
import argparse
import getpass
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from gateway.rover_v1.tb_dashboard import (build_dashboard, create_dashboard,  # noqa: E402
                                           export_json)
from gateway.rover_v1.thingsboard import (DEFAULT_CREDENTIALS_PATH, ProvisionError,  # noqa: E402
                                          ThingsBoardHttpSender, provision, urllib_http,
                                          write_credentials)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", help="ThingsBoard base URL, e.g. https://thingsboard.cloud")
    parser.add_argument("--dry-run", action="store_true", help="only look up devices; change nothing")
    parser.add_argument("--out", type=Path, default=DEFAULT_CREDENTIALS_PATH,
                        help="where to save device tokens (keep outside the repository)")
    parser.add_argument("--smoke", action="store_true", help="send one simulated telemetry point per device")
    parser.add_argument("--dashboard", action="store_true",
                        help="create the rover dashboard only (devices and tokens untouched)")
    parser.add_argument("--export-dashboard", type=Path, metavar="PATH",
                        help="write the dashboard JSON for manual import and exit (no key needed)")
    args = parser.parse_args()

    if args.export_dashboard:
        args.export_dashboard.write_text(export_json(build_dashboard()), encoding="utf-8")
        print(f"Dashboard JSON written to {args.export_dashboard}")
        return 0
    if not args.url:
        parser.error("--url is required")

    repo = Path(__file__).resolve().parents[1]
    out = args.out.expanduser().resolve()
    if repo in out.parents:
        parser.error("--out must be outside the repository so tokens cannot be committed")

    api_key = os.environ.get("TB_API_KEY") or getpass.getpass("ThingsBoard API key (hidden): ")
    if args.dashboard:
        try:
            res = create_dashboard(args.url, api_key, urllib_http, build_dashboard(),
                                   dry_run=args.dry_run)
        except (ProvisionError, OSError) as exc:
            print(f"FAILED: {exc}", file=sys.stderr)
            return 1
        finally:
            api_key = None  # noqa: F841
        print(f"dashboard '{res['title']}': {res['action']}" + (f" (id {res['id']})" if "id" in res else ""))
        return 0
    try:
        result = provision(args.url, api_key, urllib_http, dry_run=args.dry_run)
    except (ProvisionError, OSError) as exc:
        print(f"FAILED: {exc}", file=sys.stderr)
        return 1
    finally:
        api_key = None  # noqa: F841 - drop the reference as early as possible

    for name, entry in result["devices"].items():
        print(f"{name}: {entry['action']}" + (f" (id {entry['id']})" if "id" in entry else ""))
    if args.dry_run:
        print("Dry run: nothing created, no tokens saved.")
        return 0

    path = write_credentials(out, result)
    print(f"Device tokens saved to {path} (mode 600). API key was not stored.")

    if args.smoke:
        tokens = {n: d["access_token"] for n, d in result["devices"].items()}
        sender = ThingsBoardHttpSender(result["url"], tokens)
        now = int(time.time() * 1000)
        for name in tokens:
            try:
                sender(name, [{"event_id": f"setup-{name}", "utc_ms": now,
                               "values": {"setup_check": True, "simulated": True}}])
                print(f"{name}: smoke telemetry accepted")
            except OSError as exc:
                print(f"{name}: smoke telemetry FAILED ({exc})", file=sys.stderr)
                return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
