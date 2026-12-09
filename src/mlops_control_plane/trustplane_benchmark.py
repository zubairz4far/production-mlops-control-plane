"""Synthetic TrustPlane benchmark; external checkpoint is NOT a blockchain proof."""

from __future__ import annotations

import argparse
import json
import platform
import statistics
import tempfile
from functools import partial
from pathlib import Path
from time import perf_counter

from .audit_integrity import canonical_bytes, checkpoint, verify
from .signed_checkpoint import manifest, openssl, verify_manifest
from .store import Store


def measure(operation, repeats: int) -> dict[str, float]:
    samples = []
    for _ in range(repeats):
        start = perf_counter()
        operation()
        samples.append((perf_counter() - start) * 1000)
    return {"median_ms": statistics.median(samples), "min_ms": min(samples),
            "max_ms": max(samples)}


def run(sizes: list[int], repeats: int) -> dict[str, object]:
    if not sizes or any(size < 1 for size in sizes) or repeats < 1:
        raise ValueError("sizes and repeats must be positive")
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        private = root / "private.pem"
        public = root / "public.pem"
        openssl("genpkey", "-algorithm", "ED25519", "-out", str(private))
        openssl("pkey", "-in", str(private), "-pubout", "-out", str(public))
        for index, size in enumerate(sizes):
            db = root / f"synthetic-{index}.db"
            store = Store(db)
            try:
                with store.transaction() as connection:
                    connection.executemany(
                        "INSERT INTO audit_events (event_type, entity_type, entity_id, "
                        "payload_json, created_at) VALUES (?, ?, ?, ?, ?)",
                        (
                            ("REGISTER", "model", n, '{"synthetic":true}', "2026-01-01")
                            for n in range(size)
                        ),
                    )
                original = checkpoint(db)
                signed = manifest(db, private, "synthetic", 1)
                external = canonical_bytes(signed)
                assert verify(db, original)
                assert verify_manifest(db, signed, public, "synthetic", 1)
                metrics = {
                    "checkpoint_create": measure(partial(checkpoint, db), repeats),
                    "checkpoint_verify": measure(partial(verify, db, original), repeats),
                    "signed_create": measure(
                        partial(manifest, db, private, "synthetic", 1), repeats
                    ),
                    "signed_verify": measure(
                        partial(verify_manifest, db, signed, public, "synthetic", 1), repeats
                    ),
                }
                with store.transaction() as connection:
                    connection.execute("DROP TRIGGER audit_events_no_update")
                    connection.execute(
                        "UPDATE audit_events SET payload_json = 'forged' WHERE id = 1"
                    )
                    connection.execute(
                        "CREATE TRIGGER audit_events_no_update BEFORE UPDATE ON audit_events "
                        "BEGIN SELECT RAISE(ABORT, 'audit events are immutable'); END"
                    )
                rewritten = checkpoint(db)
                # Simulate signing-key compromise separately: reissue with the same key.
                reissued = manifest(db, private, "synthetic", 1)
                outcomes = {
                    "sqlite_trigger_present_after_attack": store.fetchone(
                        "SELECT name FROM sqlite_master WHERE name = 'audit_events_no_update'"
                    ) is not None,
                    "local_recomputed_checkpoint_accepts": verify(db, rewritten),
                    "original_checkpoint_detects": not verify(db, original),
                    "original_signed_manifest_detects": not verify_manifest(
                        db, signed, public, "synthetic", 1
                    ),
                    "compromised_signer_reissue_accepts": verify_manifest(
                        db, reissued, public, "synthetic", 1
                    ),
                    "external_original_manifest_detects_reissue": (
                        canonical_bytes(reissued) != external
                    ),
                }
                results.append({
                    "events": size, "checkpoint_bytes": len(canonical_bytes(original)),
                    "signed_manifest_bytes": len(external), "latency": metrics,
                    "observed_outcomes": outcomes,
                })
            finally:
                store.connection.close()
    return {
        "format": "trustplane-synthetic-benchmark-v1",
        "python": platform.python_version(),
        "platform": platform.platform(),
        "openssl": openssl("version").decode().strip(),
        "repeats": repeats,
        "external_reference": "simulated independent retained bytes, not Bitcoin",
        "bitcoin_verified": False,
        "results": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sizes", nargs="+", type=int, default=[100, 1000, 10000])
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run(args.sizes, args.repeats)
    with args.output.open("x", encoding="utf-8") as output:
        json.dump(result, output, indent=2)
        output.write("\n")


if __name__ == "__main__":
    main()
