"""Upgrade the original public synthetic timestamp; never create a replacement stamp."""

from __future__ import annotations

import argparse
import base64
import json
from datetime import UTC, datetime
from pathlib import Path

from mlops_control_plane.anchor import inspect_receipt, upgrade

ORIGINAL = "ac31d33d6173d3e15f9fa40b5bab9df41e5289dd8c414d7d5ca99536923c1ad9"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    source = json.loads(Path("evals/results/trustplane_live_initial.json").read_text())
    output = args.output
    output.mkdir(parents=True, exist_ok=False)
    manifest = output / "signed.json"
    receipt = output / "original.ots"
    manifest.write_bytes(base64.b64decode(source["files"]["signed.json"], validate=True))
    receipt.write_bytes(base64.b64decode(source["files"]["signed.json.ots"], validate=True))
    before = inspect_receipt(manifest, receipt)
    if before["manifest_sha256"] != ORIGINAL:
        raise ValueError("unexpected original manifest")
    allowed = {
        "https://alice.btc.calendar.opentimestamps.org",
        "https://bob.btc.calendar.opentimestamps.org",
        "https://btc.calendar.catallaxy.com",
        "https://finney.calendar.eternitywall.com",
    }
    if not set(before["pending_calendars"]).issubset(allowed):
        raise ValueError("unexpected calendar endpoint")
    upgraded = output / "upgraded.ots"
    started = datetime.now(UTC).isoformat()
    after = upgrade(manifest, receipt, upgraded)
    report = {
        "format": "trustplane-upgrade-v1",
        "original_run": source["run_id"],
        "started_utc": started,
        "observed_utc": datetime.now(UTC).isoformat(),
        "before": before,
        "after": after,
        "independent_node_verified": False,
    }
    (output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    for name in ("upgraded.ots", "report.json"):
        print(f"EVIDENCE {name} {base64.b64encode((output / name).read_bytes()).decode()}")


if __name__ == "__main__":
    main()
