import copy

import pytest

from mlops_control_plane.merkle import MerkleTree, read_records, verify_proof
from mlops_control_plane.store import Store


def records(count):
    return [
        {
            "id": i + 1, "event_type": "REGISTER", "entity_type": "model",
            "entity_id": i, "payload_json": "{}", "created_at": "2026-01-01",
        }
        for i in range(count)
    ]


@pytest.mark.parametrize("count", [1, 2, 3, 5, 8, 17, 100])
def test_every_position(count):
    rows = records(count)
    tree = MerkleTree(rows)
    for index, record in enumerate(rows):
        proof = tree.proof(index)
        assert verify_proof(record, proof, tree.checkpoint())
        assert len(proof["siblings"]) == (count - 1).bit_length()


def test_malformed_and_tampered_proofs():
    rows = records(5)
    tree = MerkleTree(rows)
    root = tree.checkpoint()
    proof = tree.proof(4)
    changed = dict(rows[4], payload_json="tampered")
    assert not verify_proof(changed, proof, root)
    assert not verify_proof(rows[4], proof, dict(root, event_count=6))
    for changes in [
        {"index": 3}, {"index": True}, {"siblings": []},
        {"siblings": ["0" * 64] * 3}, {"format": "wrong"},
        {"siblings": proof["siblings"] + ["0" * 64]},
    ]:
        assert not verify_proof(rows[4], dict(proof, **changes), root)
    modified = copy.deepcopy(proof)
    modified["siblings"][0] = "0" * 64
    assert not verify_proof(rows[4], modified, root)


def test_order_count_and_deletion():
    rows = records(5)
    tree = MerkleTree(rows)
    assert tree.root != MerkleTree(rows[:-1]).root
    assert tree.root != MerkleTree(rows + records(6)[-1:]).root
    with pytest.raises(ValueError):
        MerkleTree(list(reversed(rows)))
    with pytest.raises(ValueError):
        MerkleTree(rows + rows[-1:])
    with pytest.raises(ValueError):
        MerkleTree([])


def test_existing_database_read_only(tmp_path):
    path = tmp_path / "audit.db"
    store = Store(path)
    try:
        with store.transaction() as connection:
            connection.execute(
                "INSERT INTO audit_events (event_type, entity_type, entity_id, "
                "payload_json, created_at) VALUES ('REGISTER', 'model', 1, '{}', '2026-01-01')"
            )
        rows = read_records(path)
        tree = MerkleTree(rows)
        assert verify_proof(rows[0], tree.proof(0), tree.checkpoint())
        assert read_records(path) == rows
    finally:
        store.connection.close()
