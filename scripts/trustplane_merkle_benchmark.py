"""Compare full hash-chain verification with Merkle inclusion on synthetic records."""

from __future__ import annotations

import argparse
import json
import platform
import statistics
import tempfile
from functools import partial
from pathlib import Path
from time import perf_counter_ns

from mlops_control_plane.audit_integrity import canonical_bytes, checkpoint, verify
from mlops_control_plane.merkle import MerkleTree, read_records, verify_proof
from mlops_control_plane.store import Store


def median_ms(operation, repeats: int) -> float:
    durations = []
    for _ in range(repeats):
        start = perf_counter_ns()
        operation()
        durations.append((perf_counter_ns() - start) / 1_000_000)
    return statistics.median(durations)


def run(size: int, repeats: int) -> dict[str, object]:
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "audit.db"
        store = Store(path)
        try:
            with store.transaction() as connection:
                connection.executemany(
                    "INSERT INTO audit_events (event_type, entity_type, entity_id, "
                    "payload_json, created_at) VALUES (?, ?, ?, ?, ?)",
                    (("REGISTER", "model", i, "{}", "2026-01-01") for i in range(size)),
                )
            records = read_records(path)
            old = checkpoint(path)
            tree = MerkleTree(records)
            index = size // 2
            record = records[index]
            proof = tree.proof(index)
            root = tree.checkpoint()
            assert verify(path, old)
            assert verify_proof(record, proof, root)
            assert not verify_proof(dict(record, payload_json="forged"), proof, root)
            return {
                "records": size,
                "proof_hashes": len(proof["siblings"]),
                "proof_json_bytes": len(canonical_bytes(proof)),
                "root_json_bytes": len(canonical_bytes(root)),
                "full_chain_verify_median_ms": median_ms(partial(verify, path, old), repeats),
                "tree_build_median_ms": median_ms(partial(MerkleTree, records), repeats),
                "proof_create_median_ms": median_ms(partial(tree.proof, index), repeats),
                "proof_verify_median_ms": median_ms(
                    partial(verify_proof, record, proof, root), repeats
                ),
                "modified_record_rejected": True,
            }
        finally:
            store.connection.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = {
        "format": "trustplane-merkle-benchmark-v1",
        "python": platform.python_version(),
        "platform": platform.platform(),
        "repeats": 10,
        "scope": "local full-history DB scan vs one prebuilt-tree inclusion proof",
        "results": [run(size, 10) for size in (100, 1000, 10000)],
    }
    with args.output.open("x") as output:
        json.dump(result, output, indent=2)
        output.write("\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
