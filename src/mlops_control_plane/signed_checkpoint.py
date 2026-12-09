"""Ed25519-signed audit checkpoint manifests using OpenSSL 3."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

from .audit_integrity import canonical_bytes, checkpoint, verify

FORMAT = "trustplane-signed-checkpoint-v1"
DOMAIN = b"trustplane:signed-checkpoint:v1\x00"
ED25519_SPKI = bytes.fromhex("302a300506032b6570032100")


def openssl(*args: str, data: bytes | None = None) -> bytes:
    return subprocess.run(
        ["openssl", *args], input=data, capture_output=True, check=True, timeout=30
    ).stdout


def key_id(key: Path, *, private: bool = False) -> str:
    mode = [] if private else ["-pubin"]
    der = openssl("pkey", *mode, "-in", str(key), "-pubout", "-outform", "DER")
    if len(der) != 44 or not der.startswith(ED25519_SPKI):
        raise ValueError("only Ed25519 keys are supported")
    return hashlib.sha256(der).hexdigest()


def manifest(
    database: Path, private_key: Path, ledger_id: str, sequence: int
) -> dict[str, object]:
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,128}", ledger_id):
        raise ValueError("invalid ledger identity")
    if type(sequence) is not int or sequence < 1:
        raise ValueError("sequence must be a positive integer")
    payload = {
        "format": FORMAT,
        "ledger_id": ledger_id,
        "sequence": sequence,
        "key_id": key_id(private_key, private=True),
        "checkpoint": checkpoint(database),
    }
    with tempfile.TemporaryDirectory() as directory:
        message = Path(directory) / "message"
        message.write_bytes(DOMAIN + canonical_bytes(payload))
        signature = openssl(
            "pkeyutl", "-sign", "-rawin", "-inkey", str(private_key), "-in", str(message)
        )
    if len(signature) != 64:
        raise ValueError("invalid Ed25519 signature length")
    return {"payload": payload, "signature": signature.hex()}


def verify_manifest(
    database: Path,
    envelope: object,
    public_key: Path,
    ledger_id: str,
    sequence: int,
) -> bool:
    """Require an independently pinned public key, ledger ID and exact sequence."""
    if not isinstance(envelope, dict) or set(envelope) != {"payload", "signature"}:
        return False
    payload = envelope["payload"]
    if not isinstance(payload, dict) or set(payload) != {
        "format", "ledger_id", "sequence", "key_id", "checkpoint"
    }:
        return False
    if (
        payload["format"] != FORMAT
        or not isinstance(ledger_id, str)
        or not re.fullmatch(r"[A-Za-z0-9._-]{1,128}", ledger_id)
        or payload["ledger_id"] != ledger_id
        or type(sequence) is not int
        or sequence < 1
        or type(payload["sequence"]) is not int
        or payload["sequence"] != sequence
        or payload["key_id"] != key_id(public_key)
    ):
        return False
    signature = envelope["signature"]
    if not isinstance(signature, str) or not re.fullmatch(r"[0-9a-f]{128}", signature):
        return False
    with tempfile.TemporaryDirectory() as directory:
        message = Path(directory) / "message"
        sigfile = Path(directory) / "signature"
        message.write_bytes(DOMAIN + canonical_bytes(payload))
        sigfile.write_bytes(bytes.fromhex(signature))
        try:
            openssl(
                "pkeyutl", "-verify", "-rawin", "-pubin", "-inkey", str(public_key),
                "-in", str(message), "-sigfile", str(sigfile),
            )
        except subprocess.CalledProcessError:
            return False
    return verify(database, payload["checkpoint"])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["sign", "verify"])
    parser.add_argument("database", type=Path)
    parser.add_argument("manifest_file", type=Path)
    parser.add_argument("--key", required=True, type=Path)
    parser.add_argument("--ledger-id", required=True)
    parser.add_argument("--sequence", required=True, type=int)
    args = parser.parse_args(argv)
    try:
        if args.command == "sign":
            result = manifest(args.database, args.key, args.ledger_id, args.sequence)
            with args.manifest_file.open("xb") as output:
                output.write(canonical_bytes(result) + b"\n")
            print("SIGNED: local manifest; no blockchain confirmation")
            return 0
        result = verify_manifest(
            args.database, json.loads(args.manifest_file.read_bytes()),
            args.key, args.ledger_id, args.sequence,
        )
        print("MATCH: signature and audit prefix valid" if result else "MISMATCH")
        return 0 if result else 1
    except (OSError, ValueError, TypeError, sqlite3.Error, subprocess.SubprocessError) as exc:
        print(f"Signed-checkpoint operation failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
