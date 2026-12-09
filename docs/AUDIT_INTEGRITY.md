# Audit integrity checkpoints — phase 1

The existing SQLite update/delete triggers protect normal application writes. A database
administrator can remove those triggers. This optional, read-only CLI commits to the
exact stored audit rows in increasing ID order using a versioned SHA-256 hash chain.
It does not change the existing schema, API, or frozen lifecycle benchmark.

## Try it

Use an existing nonempty control-plane database; never run destructive experiments on
a real database.

```sh
python -m mlops_control_plane.audit_integrity create ./control-plane.db ./checkpoint.json
python -m mlops_control_plane.audit_integrity verify ./control-plane.db ./checkpoint.json
pytest -q tests/test_audit_integrity.py
```

The JSON contains a format version, event count, last event ID and final digest, not
raw events. The verifier reconstructs the chain through that ID. Appending new events
does not invalidate an old checkpoint; changes within its historical prefix do.
The CLI exits nonzero on mismatches or errors. The checkpoint is not overwritten.

## Trust boundary

Keep the exact checkpoint bytes, expected ledger identity and checkpoint sequence in
an independently controlled location, ideally retention-locked storage. A hash alone
does not authenticate the writer. An attacker who can replace both the database and
the trusted checkpoint can fool local verification. Missing or rewritten events after
the latest trusted checkpoint are not covered. An event fabricated before capture
can be committed just like a genuine event. Hashes are not encryption or backups.

## Optional manual Bitcoin anchoring

The checkpoint is ready to timestamp using the official OpenTimestamps client:
https://github.com/opentimestamps/opentimestamps-client

Install it in a separate environment and use:

```sh
ots stamp checkpoint.json
ots upgrade checkpoint.json.ots
ots verify checkpoint.json.ots
```

The first command can produce a pending receipt; upgrade after a Bitcoin attestation
is available. Independent verification with the official Python client requires a
synced Bitcoin Core node. Keep both checkpoint.json and checkpoint.json.ots in
independent storage. Validate the external proof before comparing the database.
A timestamp proves that a commitment existed by a block; it does not prove that
the record is truthful or that its author is authorized. Establish ledger identity
and the expected latest checkpoint separately.

No live Bitcoin transaction or proof is bundled in this phase. Automatic anchoring,
signing, external checkpoint sequencing, and operational monitoring are future work.
