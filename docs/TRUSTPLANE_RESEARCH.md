# TrustPlane research protocol (working draft, 2026-12-09)

## Question and scope

Does independently retained, authenticated evidence improve detection of privileged
historical audit manipulation across AI control planes and agent gateways, and at what
cost? Hash chains, signatures and blockchain timestamping are established techniques;
the contribution under investigation is a cross-system protocol and reproducible
comparison. No claim of novelty or blockchain confirmation is made yet.

## Preliminary related work (not a systematic review)

- Schneier and Kelsey, Secure Audit Logs to Support Computer Forensics (1999):
  https://doi.org/10.1145/317087.317089
- AuditableLLM, hash-chain-backed model update audit:
  https://www.mdpi.com/2079-9292/15/1/56
- Immutable AI, blockchain-based MLOps for solar forecasting and anomaly logging:
  https://www.sciencedirect.com/science/article/pii/S1474034626006671
- TRACE, cryptographic decision provenance for multi-agent systems:
  https://doi.org/10.1109/BigDataSecurity69476.2026.00021
- A Black Box for Agentic Processes (preprint):
  https://arxiv.org/abs/2609.04017
- CapChain, capability-bound provenance for multi-agent LLM systems:
  https://www.mdpi.com/2076-3417/16/15/7776

Record search date, database, exact query, inclusion/exclusion and duplicate removal
before a full literature review. Suggested queries: ("MLOps" OR "AI agent" OR
"model provenance") AND ("tamper-evident" OR "blockchain" OR "cryptographic audit").
Screen abstracts, then full text. Do not infer novelty from keyword counts.

## Threat model

T1: privileged SQLite writer, without access to independent evidence or signer.
T2: writer who can replace local checkpoints but not the pinned signer.
T3: writer with the signing key, but without control of the independently retained
latest commitment. T4: omission or fabrication before capture; outside the integrity
guarantee. Availability, privacy, key theft and chain finality are separate concerns.

Compare SQLite triggers, local recomputed hashes, signed manifests with pinned
public keys, and independently retained signed manifests. A real Bitcoin-anchored
variant is a separate experiment, not a synonym for retained local bytes.
Signed checkpoints do not provide forward security after key compromise, and an
old valid signature is not evidence of freshness without trusted sequence state.

## Run the experiment

Requires Python and OpenSSL 3. All records and temporary keys are synthetic.

```sh
python -m mlops_control_plane.trustplane_benchmark --sizes 100 1000 10000 \
  --repeats 5 --output /tmp/trustplane.json
```

Measure checkpoint generation and verification wall-clock latency, serialized
evidence size, and specific attack outcomes. Report medians, min/max and environment.
These are preliminary local measurements, not production throughput or real chain
latency. Future work: repeated randomized attack trials, p95 distributions, memory
and storage overhead, separate signer host, anchor batching, external verifier,
and MCP integration. Report failures and negative results. Do not adjust frozen
evaluation cases after observing outcomes.

## Real Bitcoin proof protocol (pending)

Create a synthetic signed manifest using the signed-checkpoint CLI. Timestamp the
exact manifest bytes with the official OpenTimestamps client. Preserve the manifest,
receipt, public key and independently expected ledger ID/sequence. Record UTC
submission time, pending status, upgrade time, attested Bitcoin block height and
observed confirmations; verify against a synced independent Bitcoin Core node.
Repeat on modified bytes (must not validate against original receipt), and document
availability/confirmation delays. Never submit customer data or private keys.
See https://github.com/opentimestamps/opentimestamps-client.

## Signing quickstart

```sh
umask 077
openssl genpkey -algorithm ED25519 -out private.pem
openssl pkey -in private.pem -pubout -out public.pem
python -m mlops_control_plane.signed_checkpoint sign control-plane.db signed.json \
  --key private.pem --ledger-id demo-mlops --sequence 1
python -m mlops_control_plane.signed_checkpoint verify control-plane.db signed.json \
  --key public.pem --ledger-id demo-mlops --sequence 1
```

This signs a domain-separated canonical payload containing ledger ID, sequence,
key fingerprint and phase-1 checkpoint. Key generation is for local experiments
only. Keep the private key outside Git, isolate the signer in production, and pin
public key and expected sequence independently. Never automatically trust a key
or sequence supplied by the database. Never overwrite a signed manifest.
