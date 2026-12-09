# TrustPlane phase 4: Merkle inclusion and original receipt

The original synthetic commitment was submitted on 2026-12-09. Its upgraded
receipt claims Bitcoin heights 979379 and 979382. The original and upgrade
receipts are retained independently as experimental evidence in evals/results.
A cross-check against two public header APIs verifies the OTS inclusion path
under the assumption those APIs report the canonical chain. It does not validate
the entire chain or replace a trusted synchronized Bitcoin Core node.

## Merkle design

The new MerkleTree constructs ordered SHA-256 leaves from exact audit row
fields, with separate domain tags for leaves, parents and count-bound roots.
Odd levels duplicate the last node; the verifier enforces that convention,
the position, depth and committed leaf count. IDs must increase strictly.

Build requires O(n) time and memory. Given a constructed tree, generating or
checking a single inclusion proof requires O(log n) hashes. The verifier
must obtain the expected root independently; a root supplied by the same
untrusted record provider is not evidence of integrity. This version is a
standalone local primitive, not yet included in a signed or anchored manifest.
It proves inclusion, not completeness, freshness, absence or audit semantics.

## Reproduce

```sh
pytest -q tests/test_merkle.py
python scripts/trustplane_merkle_benchmark.py --output /tmp/merkle.json
```

The experiment compares a full DB hash-chain verification with a single
in-memory Merkle inclusion check using 100, 1000 and 10000 synthetic events.
These are different workloads. Tree construction is measured separately;
database loading, signature verification and blockchain verification are
not included in the Merkle inclusion latency. Proofs disclose the supplied
record and its sibling digests, not the entire history. Avoid disclosing
sensitive records or low-entropy commitments without a privacy design.
