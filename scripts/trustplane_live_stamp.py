"""Create one synthetic signed checkpoint and submit its commitment to OTS."""

from __future__ import annotations

import argparse
import base64
import json
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from mlops_control_plane.anchor import inspect_receipt, stamp
from mlops_control_plane.audit_integrity import canonical_bytes
from mlops_control_plane.signed_checkpoint import manifest, openssl, verify_manifest
from mlops_control_plane.store import Store


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output
    output.mkdir(parents=True, exist_ok=False)
    db = output / "synthetic.db"
    store = Store(db)
    try:
        with store.transaction() as connection:
            connection.executemany(
                "INSERT INTO audit_events (event_type, entity_type, entity_id, "
                "payload_json, created_at) VALUES (?, ?, ?, ?, ?)",
                [
                    ("REGISTER", "model", 1, '{"synthetic":true}', "2026-01-01"),
                    ("APPROVE", "model", 1, '{"synthetic":true}', "2026-01-02"),
                    ("DEPLOY", "model", 1, '{"synthetic":true}', "2026-01-03"),
                ],
            )
    finally:
        store.connection.close()
    signed = output / "signed.json"
    public = output / "public.pem"
    receipt = output / "signed.json.ots"
    with tempfile.TemporaryDirectory() as directory:
        private = Path(directory) / "private.pem"
        openssl("genpkey", "-algorithm", "ED25519", "-out", str(private))
        openssl("pkey", "-in", str(private), "-pubout", "-out", str(public))
        envelope = manifest(db, private, "trustplane-public-synthetic", 1)
        signed.write_bytes(canonical_bytes(envelope) + b"\n")
        if not verify_manifest(db, envelope, public, "trustplane-public-synthetic", 1):
            raise RuntimeError("signature verification failed")
    started = datetime.now(UTC).isoformat()
    report = stamp(signed, receipt)
    report["submission_started_utc"] = started
    report["receipt_observed_utc"] = datetime.now(UTC).isoformat()
    altered = output / "tampered.json"
    altered.write_bytes(signed.read_bytes() + b" ")
    try:
        inspect_receipt(altered, receipt)
    except ValueError:
        report["modified_bytes_rejected"] = True
    else:
        raise RuntimeError("modified manifest incorrectly accepted")
    finally:
        altered.unlink()
    (output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    # All evidence is explicitly synthetic and public. No private key is retained.
    for name in ("signed.json", "signed.json.ots", "public.pem", "report.json"):
        print(f"EVIDENCE {name} {base64.b64encode((output / name).read_bytes()).decode()}")


if __name__ == "__main__":
    main()
