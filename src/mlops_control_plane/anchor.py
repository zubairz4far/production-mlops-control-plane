"""OpenTimestamps integration; receipt presence never means Bitcoin verification."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path


def inspect_receipt(manifest: Path, receipt: Path) -> dict[str, object]:
    # Optional dependency: pip install opentimestamps-client==0.8.0
    from opentimestamps.core.notary import BitcoinBlockHeaderAttestation, PendingAttestation
    from opentimestamps.core.op import OpSHA256
    from opentimestamps.core.serialize import StreamDeserializationContext
    from opentimestamps.core.timestamp import DetachedTimestampFile

    if receipt.stat().st_size > 1024 * 1024:
        raise ValueError("receipt exceeds 1 MiB")
    with receipt.open("rb") as stream:
        proof = DetachedTimestampFile.deserialize(StreamDeserializationContext(stream))
    digest = hashlib.sha256(manifest.read_bytes()).digest()
    if type(proof.file_hash_op) is not OpSHA256 or proof.file_digest != digest:
        raise ValueError("receipt does not match manifest SHA-256")
    heights = set()
    calendars = set()
    for _, attestation in proof.timestamp.all_attestations():
        if isinstance(attestation, BitcoinBlockHeaderAttestation):
            heights.add(attestation.height)
        elif isinstance(attestation, PendingAttestation):
            uri = attestation.uri
            calendars.add(uri.decode("ascii") if isinstance(uri, bytes) else uri)
    if heights:
        status = "ATTESTATION_UNVERIFIED"
    elif calendars:
        status = "PENDING"
    else:
        status = "UNSUPPORTED"
    return {
        "status": status,
        "manifest_sha256": digest.hex(),
        "receipt_sha256": hashlib.sha256(receipt.read_bytes()).hexdigest(),
        "claimed_bitcoin_heights": sorted(heights),
        "pending_calendars": sorted(calendars),
        "bitcoin_verified": False,
    }


def run_ots(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["ots", *args], capture_output=True, text=True, timeout=120)


def stamp(manifest: Path, receipt: Path) -> dict[str, object]:
    # Work on a snapshot, not a mutable source file or caller-chosen command arguments.
    with tempfile.TemporaryDirectory() as directory:
        snapshot = Path(directory) / "manifest.json"
        snapshot.write_bytes(manifest.read_bytes())
        result = run_ots("stamp", str(snapshot))
        if result.returncode:
            raise RuntimeError("OTS calendar submission failed: " + result.stderr[-1000:])
        proof = snapshot.with_suffix(".json.ots")
        report = inspect_receipt(snapshot, proof)
        if report["status"] == "UNSUPPORTED":
            raise ValueError("receipt contains no supported attestation")
        with receipt.open("xb") as output:
            output.write(proof.read_bytes())
        return report


def upgrade(manifest: Path, receipt: Path, output: Path) -> dict[str, object]:
    inspect_receipt(manifest, receipt)
    with tempfile.TemporaryDirectory() as directory:
        snapshot = Path(directory) / "manifest.json"
        snapshot.write_bytes(manifest.read_bytes())
        proof = snapshot.with_suffix(".json.ots")
        proof.write_bytes(receipt.read_bytes())
        result = run_ots("upgrade", str(proof))
        report = inspect_receipt(snapshot, proof)
        if result.returncode and report["status"] != "PENDING":
            raise RuntimeError("OTS upgrade failed: " + result.stderr[-1000:])
        with output.open("xb") as destination:
            destination.write(proof.read_bytes())
        return report


def verify_bitcoin(manifest: Path, receipt: Path) -> dict[str, object]:
    with tempfile.TemporaryDirectory() as directory:
        snapshot = Path(directory) / "manifest.json"
        snapshot.write_bytes(manifest.read_bytes())
        proof = snapshot.with_suffix(".json.ots")
        proof.write_bytes(receipt.read_bytes())
        report = inspect_receipt(snapshot, proof)
        if report["status"] != "ATTESTATION_UNVERIFIED":
            return report
        # Official CLI verifies against the configured Bitcoin Core node.
        # Never pass --no-bitcoin or accept a calendar response as confirmation.
        result = run_ots("verify", str(proof))
        if result.returncode == 0:
            report["status"] = "BITCOIN_VERIFIED"
            report["bitcoin_verified"] = True
        else:
            report["status"] = "VERIFICATION_FAILED"
        return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["stamp", "inspect", "upgrade", "verify"])
    parser.add_argument("manifest", type=Path)
    parser.add_argument("receipt", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "stamp":
            report = stamp(args.manifest, args.receipt)
        elif args.command == "inspect":
            report = inspect_receipt(args.manifest, args.receipt)
        elif args.command == "upgrade":
            if args.output is None:
                parser.error("upgrade requires --output (preserve original receipt)")
            report = upgrade(args.manifest, args.receipt, args.output)
        else:
            report = verify_bitcoin(args.manifest, args.receipt)
        print(json.dumps(report, indent=2))
        if args.command == "verify":
            return 0 if report["bitcoin_verified"] else 1
        return 0 if report["status"] != "UNSUPPORTED" else 1
    except Exception as exc:
        # Third-party proof parsing can raise multiple protocol-specific exceptions.
        print(f"Anchor operation failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
