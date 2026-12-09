"""Cross-check the original OTS proof against two public Bitcoin header APIs.

This checks inclusion under an explorer trust assumption, not full-node consensus.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from urllib.request import urlopen

from bitcoin.core import CBlockHeader
from opentimestamps.core.notary import BitcoinBlockHeaderAttestation
from opentimestamps.core.serialize import StreamDeserializationContext
from opentimestamps.core.timestamp import DetachedTimestampFile

APIS = ("https://blockstream.info/api", "https://mempool.space/api")
ORIGINAL = "ac31d33d6173d3e15f9fa40b5bab9df41e5289dd8c414d7d5ca99536923c1ad9"


def get_text(url: str) -> str:
    with urlopen(url, timeout=20) as response:
        return response.read(4096).decode("ascii").strip()


def header_from(api: str, height: int) -> tuple[str, str]:
    block_hash = get_text(f"{api}/block-height/{height}")
    if not re.fullmatch(r"[0-9a-f]{64}", block_hash):
        raise ValueError("invalid block hash")
    header = get_text(f"{api}/block/{block_hash}/header")
    if not re.fullmatch(r"[0-9a-f]{160}", header):
        raise ValueError("invalid block header")
    raw = bytes.fromhex(header)
    actual = hashlib.sha256(hashlib.sha256(raw).digest()).digest()[::-1].hex()
    if actual != block_hash:
        raise ValueError("header hash mismatch")
    return block_hash, header


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    original = json.loads(Path("evals/results/trustplane_live_initial.json").read_text())
    upgraded = json.loads(Path("evals/results/trustplane_live_upgrade.json").read_text())
    manifest = base64.b64decode(original["files"]["signed.json"], validate=True)
    receipt = base64.b64decode(upgraded["files"]["upgraded.ots"], validate=True)
    proof = DetachedTimestampFile.deserialize(StreamDeserializationContext(io.BytesIO(receipt)))
    if hashlib.sha256(manifest).hexdigest() != ORIGINAL or proof.file_digest.hex() != ORIGINAL:
        raise ValueError("original commitment mismatch")
    results = []
    for message, attestation in proof.timestamp.all_attestations():
        if not isinstance(attestation, BitcoinBlockHeaderAttestation):
            continue
        height = attestation.height
        if height not in {979379, 979382}:
            raise ValueError("unexpected attested height")
        observations = [header_from(api, height) for api in APIS]
        if observations[0] != observations[1]:
            raise ValueError("independent API disagreement")
        block_hash, header = observations[0]
        timestamp = attestation.verify_against_blockheader(
            message, CBlockHeader.deserialize(bytes.fromhex(header))
        )
        results.append({
            "height": height, "block_hash": block_hash, "header_hex": header,
            "attested_utc": datetime.fromtimestamp(timestamp, UTC).isoformat(),
            "merkle_path_verified": True,
        })
    if not results:
        raise ValueError("no Bitcoin inclusion path verified")
    result = {
        "format": "trustplane-explorer-crosscheck-v1",
        "manifest_sha256": ORIGINAL,
        "receipt_sha256": hashlib.sha256(receipt).hexdigest(),
        "observed_utc": datetime.now(UTC).isoformat(),
        "sources": APIS,
        "status": "EXPLORER_HEADER_MATCH",
        "independent_node_verified": False,
        "attestations": results,
    }
    with args.output.open("x") as output:
        json.dump(result, output, indent=2)
        output.write("\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
