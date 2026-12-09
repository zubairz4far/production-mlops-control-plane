import shutil

import pytest

from mlops_control_plane.merkle import MerkleTree
from mlops_control_plane.signed_checkpoint import openssl
from mlops_control_plane.signed_merkle import authenticate, sign_tree, verify_inclusion

pytestmark = pytest.mark.skipif(shutil.which("openssl") is None, reason="OpenSSL required")


def test_signed_inclusion_context(tmp_path):
    key, pub = tmp_path / "key.pem", tmp_path / "pub.pem"
    openssl("genpkey", "-algorithm", "ED25519", "-out", str(key))
    openssl("pkey", "-in", str(key), "-pubout", "-out", str(pub))
    row = {
        "id": 1, "event_type": "REGISTER", "entity_type": "model",
        "entity_id": 1, "payload_json": "{}", "created_at": "2026-01-01",
    }
    tree = MerkleTree([row])
    envelope = sign_tree(tree, key, "mlops", "models", 1)
    proof = tree.proof(0)
    assert verify_inclusion(row, proof, envelope, pub, "mlops", "models", 1)
    assert not verify_inclusion(row, proof, envelope, pub, "firewall", "models", 1)
    assert not verify_inclusion(row, proof, envelope, pub, "mlops", "requests", 1)
    assert not verify_inclusion(row, proof, envelope, pub, "mlops", "models", 2)
    assert not verify_inclusion(
        dict(row, payload_json="changed"), proof, envelope, pub, "mlops", "models", 1
    )
    envelope["payload"]["checkpoint"]["root_sha256"] = "0" * 64
    assert authenticate(envelope, pub, "mlops", "models", 1) is None
