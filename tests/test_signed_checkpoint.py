import copy
import shutil
from pathlib import Path

import pytest

from mlops_control_plane.audit_integrity import checkpoint
from mlops_control_plane.signed_checkpoint import main, manifest, openssl, verify_manifest
from mlops_control_plane.store import Store
from mlops_control_plane.trustplane_benchmark import run

pytestmark = pytest.mark.skipif(shutil.which("openssl") is None, reason="OpenSSL required")


def keypair(directory: Path, name: str) -> tuple[Path, Path]:
    private = directory / f"{name}.pem"
    public = directory / f"{name}.pub.pem"
    openssl("genpkey", "-algorithm", "ED25519", "-out", str(private))
    openssl("pkey", "-in", str(private), "-pubout", "-out", str(public))
    return private, public


@pytest.fixture
def example(tmp_path):
    database = tmp_path / "audit.db"
    store = Store(database)
    with store.transaction() as connection:
        connection.execute(
            "INSERT INTO audit_events (event_type, entity_type, entity_id, "
            "payload_json, created_at) VALUES (?, ?, ?, ?, ?)",
            ("REGISTER", "model", 1, "{}", "2026-01-01T00:00:00Z"),
        )
    private, public = keypair(tmp_path, "trusted")
    signed = manifest(database, private, "mlops-test", 1)
    yield database, store, private, public, signed
    store.connection.close()


def test_signature_and_context(example):
    database, _, _, public, signed = example
    assert verify_manifest(database, signed, public, "mlops-test", 1)
    assert not verify_manifest(database, signed, public, "other-ledger", 1)
    assert not verify_manifest(database, signed, public, "mlops-test", 2)


def test_signer_substitution_rejected(example, tmp_path):
    database, _, _, public, _ = example
    attacker, _ = keypair(tmp_path, "attacker")
    forged = manifest(database, attacker, "mlops-test", 1)
    assert not verify_manifest(database, forged, public, "mlops-test", 1)


def test_rewritten_database_and_checkpoint_rejected(example):
    database, store, _, public, signed = example
    with store.transaction() as connection:
        connection.execute("DROP TRIGGER audit_events_no_update")
        connection.execute("UPDATE audit_events SET payload_json = 'forged'")
    assert not verify_manifest(database, signed, public, "mlops-test", 1)
    forged = copy.deepcopy(signed)
    forged["payload"]["checkpoint"] = checkpoint(database)
    assert not verify_manifest(database, forged, public, "mlops-test", 1)


def test_cli(example, tmp_path):
    database, _, private, public, _ = example
    output = tmp_path / "signed.json"
    context = ["--ledger-id", "mlops-test", "--sequence", "1"]
    assert main(["sign", str(database), str(output), "--key", str(private), *context]) == 0
    assert main(["verify", str(database), str(output), "--key", str(public), *context]) == 0
    assert main(["sign", str(database), str(output), "--key", str(private), *context]) == 1


def test_synthetic_benchmark():
    result = run([10], 1)
    assert result["bitcoin_verified"] is False
    outcomes = result["results"][0]["observed_outcomes"]
    assert all(outcomes.values())
