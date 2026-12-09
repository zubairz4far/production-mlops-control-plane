"""Domain-separated SHA-256 Merkle commitments for ordered audit records."""

from __future__ import annotations

import hashlib
import re
import sqlite3
from contextlib import closing
from pathlib import Path

from .audit_integrity import canonical_bytes

FORMAT = "trustplane-merkle-v1"
DOMAIN = b"trustplane-merkle-v1:"
MAX_LEAVES = 2**63 - 1
FIELDS = {"id", "event_type", "entity_type", "entity_id", "payload_json", "created_at"}


def digest(data: bytes) -> bytes:
    return hashlib.sha256(DOMAIN + data).digest()


def leaf(record: dict[str, object]) -> bytes:
    if set(record) != FIELDS or type(record["id"]) is not int or record["id"] < 1:
        raise ValueError("invalid audit record")
    return digest(b"leaf\x00" + canonical_bytes(record))


def parent(left: bytes, right: bytes) -> bytes:
    return digest(b"node\x00" + left + right)


def commitment(top: bytes, count: int) -> str:
    return digest(b"root\x00" + count.to_bytes(8, "big") + top).hex()


def read_records(database: Path) -> list[dict[str, object]]:
    uri = database.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            "SELECT id, event_type, entity_type, entity_id, payload_json, created_at "
            "FROM audit_events ORDER BY id"
        )
        return [dict(row) for row in rows]


class MerkleTree:
    """Construct once in O(n); generate positional proofs in O(log n)."""

    def __init__(self, records: list[dict[str, object]]) -> None:
        if not 1 <= len(records) <= MAX_LEAVES:
            raise ValueError("invalid record count")
        leaves = [leaf(record) for record in records]
        ids = [record["id"] for record in records]
        if any(left >= right for left, right in zip(ids, ids[1:], strict=False)):
            raise ValueError("record IDs must be strictly increasing")
        self.levels = [leaves]
        self.count = len(records)
        while len(self.levels[-1]) > 1:
            level = self.levels[-1]
            self.levels.append([
                parent(level[i], level[min(i + 1, len(level) - 1)])
                for i in range(0, len(level), 2)
            ])
        self.root = commitment(self.levels[-1][0], self.count)

    def checkpoint(self) -> dict[str, object]:
        return {"format": FORMAT, "event_count": self.count, "root_sha256": self.root}

    def proof(self, index: int) -> dict[str, object]:
        if type(index) is not int or not 0 <= index < self.count:
            raise ValueError("invalid proof position")
        siblings = []
        position = index
        for level in self.levels[:-1]:
            sibling = position ^ 1
            siblings.append(level[min(sibling, len(level) - 1)].hex())
            position //= 2
        return {"format": FORMAT, "index": index, "siblings": siblings}


def verify_proof(
    record: dict[str, object], proof: object, trusted: object
) -> bool:
    """Verify inclusion against an independently authenticated root and record count."""
    try:
        if not isinstance(proof, dict) or set(proof) != {"format", "index", "siblings"}:
            return False
        if not isinstance(trusted, dict) or set(trusted) != {
            "format", "event_count", "root_sha256"
        }:
            return False
        if proof["format"] != FORMAT or trusted["format"] != FORMAT:
            return False
        count = trusted["event_count"]
        index = proof["index"]
        siblings = proof["siblings"]
        root = trusted["root_sha256"]
        if (
            type(count) is not int
            or not 1 <= count <= MAX_LEAVES
            or type(index) is not int
            or not 0 <= index < count
            or not isinstance(siblings, list)
            or len(siblings) != (count - 1).bit_length()
            or not isinstance(root, str)
            or not re.fullmatch(r"[0-9a-f]{64}", root)
        ):
            return False
        current = leaf(record)
        width = count
        for encoded in siblings:
            if not isinstance(encoded, str) or not re.fullmatch(r"[0-9a-f]{64}", encoded):
                return False
            sibling = bytes.fromhex(encoded)
            if index % 2:
                current = parent(sibling, current)
            else:
                if index + 1 == width and sibling != current:
                    return False
                current = parent(current, sibling)
            index //= 2
            width = (width + 1) // 2
        return commitment(current, count) == root
    except (TypeError, ValueError, KeyError, OverflowError):
        return False
