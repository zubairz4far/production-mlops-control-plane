"""Offline, versioned integrity checkpoints for the control-plane audit log."""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

FORMAT = "mlops-audit-chain-v1"
GENESIS = hashlib.sha256(b"mlops-audit-chain-v1:genesis").digest()


def canonical_bytes(value: object) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
    ).encode("utf-8")


def checkpoint(database: Path, *, through_id: int | None = None) -> dict[str, object]:
    """Commit to every stored audit row in ID order, without writing to SQLite."""
    if through_id is not None and (type(through_id) is not int or through_id < 1):
        raise ValueError("through_id must be a positive integer")
    uri = database.resolve().as_uri() + "?mode=ro"
    head = GENESIS
    count = last_id = 0
    sql = (
        "SELECT id, event_type, entity_type, entity_id, payload_json, created_at "
        "FROM audit_events"
    )
    params = ()
    if through_id is not None:
        sql += " WHERE id <= ?"
        params = (through_id,)
    sql += " ORDER BY id"
    with closing(sqlite3.connect(uri, uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        for row in connection.execute(sql, params):
            # Keep payload_json exactly as stored, including whitespace.
            head = hashlib.sha256(
                b"mlops-audit-chain-v1:event\x00" + head + canonical_bytes(dict(row))
            ).digest()
            count += 1
            last_id = row["id"]
    if count == 0:
        raise ValueError("cannot checkpoint an empty audit history")
    return {
        "format": FORMAT,
        "event_count": count,
        "last_event_id": last_id,
        "head_sha256": head.hex(),
    }


def verify(database: Path, expected: object) -> bool:
    """Check the historical prefix against an independently trusted checkpoint."""
    if not isinstance(expected, dict) or expected.get("format") != FORMAT:
        raise ValueError("invalid checkpoint format")
    last_id = expected.get("last_event_id")
    if type(last_id) is not int or last_id < 1:
        raise ValueError("invalid checkpoint last_event_id")
    try:
        actual = checkpoint(database, through_id=last_id)
    except ValueError:
        return False
    # Byte equality also rejects extra fields and JSON type substitutions.
    return canonical_bytes(actual) == canonical_bytes(expected)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="command", required=True)
    for command in ("create", "verify"):
        subparser = subcommands.add_parser(command)
        subparser.add_argument("database", type=Path)
        subparser.add_argument("checkpoint_file", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "create":
            result = checkpoint(args.database)
            # Never silently overwrite an earlier checkpoint.
            with args.checkpoint_file.open("xb") as output:
                output.write(canonical_bytes(result) + b"\n")
            print("Created local checkpoint (not blockchain-verified)")
            return 0
        expected = json.loads(args.checkpoint_file.read_bytes())
        if verify(args.database, expected):
            print("MATCH: historical audit prefix matches supplied checkpoint")
            return 0
        print("MISMATCH: historical audit prefix differs", file=sys.stderr)
        return 1
    except (OSError, sqlite3.Error, ValueError, TypeError, OverflowError) as exc:
        print(f"Verification/checkpoint error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
