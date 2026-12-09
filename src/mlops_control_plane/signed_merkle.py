"""Shared signed Merkle evidence format for heterogeneous AI audit streams."""

from __future__ import annotations

import re
import subprocess
import tempfile
from pathlib import Path

from .audit_integrity import canonical_bytes
from .merkle import FORMAT as MERKLE_FORMAT
from .merkle import MerkleTree, verify_proof
from .signed_checkpoint import key_id, openssl

FORMAT = "trustplane-signed-merkle-v1"
DOMAIN = b"trustplane:signed-merkle:v1\x00"
IDENTIFIER = re.compile(r"[A-Za-z0-9._-]{1,128}")


def context_ok(ledger: str, stream: str, sequence: int) -> bool:
    return (
        isinstance(ledger, str)
        and IDENTIFIER.fullmatch(ledger) is not None
        and isinstance(stream, str)
        and IDENTIFIER.fullmatch(stream) is not None
        and type(sequence) is int
        and sequence >= 1
    )


def sign_tree(
    tree: MerkleTree, private_key: Path, ledger: str, stream: str, sequence: int
) -> dict[str, object]:
    if not context_ok(ledger, stream, sequence):
        raise ValueError("invalid checkpoint context")
    payload = {
        "format": FORMAT,
        "ledger": ledger,
        "stream": stream,
        "sequence": sequence,
        "key_id": key_id(private_key, private=True),
        "checkpoint": tree.checkpoint(),
    }
    with tempfile.TemporaryDirectory() as directory:
        message = Path(directory) / "message"
        message.write_bytes(DOMAIN + canonical_bytes(payload))
        signature = openssl(
            "pkeyutl", "-sign", "-rawin", "-inkey", str(private_key), "-in", str(message)
        )
    if len(signature) != 64:
        raise ValueError("invalid Ed25519 signature")
    return {"payload": payload, "signature": signature.hex()}


def authenticate(
    envelope: object, public_key: Path, ledger: str, stream: str, sequence: int
) -> dict[str, object] | None:
    """Authenticate the root against independently supplied context and key."""
    try:
        if not context_ok(ledger, stream, sequence):
            return None
        if not isinstance(envelope, dict) or set(envelope) != {"payload", "signature"}:
            return None
        p = envelope["payload"]
        if not isinstance(p, dict) or set(p) != {
            "format", "ledger", "stream", "sequence", "key_id", "checkpoint"
        }:
            return None
        if (
            p["format"] != FORMAT
            or p["ledger"] != ledger
            or p["stream"] != stream
            or type(p["sequence"]) is not int
            or p["sequence"] != sequence
            or p["key_id"] != key_id(public_key)
        ):
            return None
        root = p["checkpoint"]
        if not isinstance(root, dict) or set(root) != {
            "format", "event_count", "root_sha256"
        }:
            return None
        if (
            root["format"] != MERKLE_FORMAT
            or type(root["event_count"]) is not int
            or not 1 <= root["event_count"] <= 2**63 - 1
            or not isinstance(root["root_sha256"], str)
            or not re.fullmatch(r"[0-9a-f]{64}", root["root_sha256"])
        ):
            return None
        sig = envelope["signature"]
        if not isinstance(sig, str) or not re.fullmatch(r"[0-9a-f]{128}", sig):
            return None
        with tempfile.TemporaryDirectory() as directory:
            message = Path(directory) / "message"
            signature = Path(directory) / "signature"
            message.write_bytes(DOMAIN + canonical_bytes(p))
            signature.write_bytes(bytes.fromhex(sig))
            openssl(
                "pkeyutl", "-verify", "-rawin", "-pubin", "-inkey", str(public_key),
                "-in", str(message), "-sigfile", str(signature),
            )
        return root
    except (ValueError, TypeError, OSError, subprocess.SubprocessError):
        return None


def verify_inclusion(
    record: dict[str, object],
    proof: object,
    envelope: object,
    public_key: Path,
    ledger: str,
    stream: str,
    sequence: int,
) -> bool:
    root = authenticate(envelope, public_key, ledger, stream, sequence)
    return root is not None and verify_proof(record, proof, root)
