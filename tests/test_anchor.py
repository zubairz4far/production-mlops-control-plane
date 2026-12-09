import hashlib
from pathlib import Path
from unittest.mock import patch

import pytest

from mlops_control_plane.anchor import inspect_receipt, verify_bitcoin

notary = pytest.importorskip("opentimestamps.core.notary")
op = pytest.importorskip("opentimestamps.core.op")
serialize = pytest.importorskip("opentimestamps.core.serialize")
ts = pytest.importorskip("opentimestamps.core.timestamp")


def make_proof(tmp_path: Path, attestation):
    manifest = tmp_path / "manifest.json"
    manifest.write_bytes(b'{"synthetic":true}')
    timestamp = ts.Timestamp(hashlib.sha256(manifest.read_bytes()).digest())
    timestamp.attestations.add(attestation)
    receipt = tmp_path / "manifest.ots"
    with receipt.open("wb") as stream:
        ts.DetachedTimestampFile(op.OpSHA256(), timestamp).serialize(
            serialize.StreamSerializationContext(stream)
        )
    return manifest, receipt


def test_pending_is_not_verified(tmp_path):
    manifest, receipt = make_proof(
        tmp_path, notary.PendingAttestation("https://alice.btc.calendar.opentimestamps.org")
    )
    assert inspect_receipt(manifest, receipt)["status"] == "PENDING"
    with patch("mlops_control_plane.anchor.run_ots") as runner:
        assert not verify_bitcoin(manifest, receipt)["bitcoin_verified"]
        runner.assert_not_called()


def test_claimed_block_is_not_verified(tmp_path):
    manifest, receipt = make_proof(tmp_path, notary.BitcoinBlockHeaderAttestation(123456))
    report = inspect_receipt(manifest, receipt)
    assert report["claimed_bitcoin_heights"] == [123456]
    assert report["status"] == "ATTESTATION_UNVERIFIED"
    with patch("mlops_control_plane.anchor.run_ots") as runner:
        runner.return_value.returncode = 1
        assert not verify_bitcoin(manifest, receipt)["bitcoin_verified"]
        runner.return_value.returncode = 0
        assert verify_bitcoin(manifest, receipt)["bitcoin_verified"]


def test_changed_manifest_rejected(tmp_path):
    manifest, receipt = make_proof(tmp_path, notary.BitcoinBlockHeaderAttestation(123456))
    manifest.write_bytes(b"tampered")
    with pytest.raises(ValueError, match="does not match"):
        inspect_receipt(manifest, receipt)
