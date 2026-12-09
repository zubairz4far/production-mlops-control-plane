# Bitcoin anchoring — phase 3

The optional OpenTimestamps adapter uses the official client and parser. Install
`opentimestamps-client==0.8.0` in a dedicated environment. No wallet is required.

```sh
python -m mlops_control_plane.anchor stamp signed.json signed.json.ots
python -m mlops_control_plane.anchor inspect signed.json signed.json.ots
python -m mlops_control_plane.anchor upgrade signed.json signed.json.ots --output upgraded.ots
python -m mlops_control_plane.anchor verify signed.json upgraded.ots
```

States: PENDING (calendar receipt), ATTESTATION_UNVERIFIED (claimed Bitcoin block
height), BITCOIN_VERIFIED (official client succeeds against configured Bitcoin Core),
VERIFICATION_FAILED or UNSUPPORTED. Only the verified state exits zero from the
verify command. Inspect never claims confirmation. The exact SHA-256 of the manifest
must match the detached proof. Upgrade preserves the original receipt.

Independent verification needs a trusted, synced Bitcoin Core mainnet node;
the wrapper does not measure confirmation depth or validate node configuration.
Pin ledger identity, sequence, public key and the expected original checkpoint
independently. Verify signature and database separately; a valid timestamp alone
does not authenticate the writer, prove data truth or guarantee freshness.

The synthetic-only live workflow is manually triggered (or by the
trustplane-live-stamp PR label). It generates a temporary Ed25519 key and three
synthetic events, submits a commitment, tests modified manifest rejection, and
retains public evidence as a CI artifact. No private key or customer data is uploaded.
A pending receipt is not a confirmed Bitcoin proof. The experiment reports
submission and receipt times, not block confirmation latency.

Reference: https://github.com/opentimestamps/opentimestamps-client
