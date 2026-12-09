import json
from pathlib import Path

import pytest

from mlops_control_plane.audit_integrity import checkpoint, main, verify
from mlops_control_plane.store import Store


def append(store: Store, payload: str = '{"version":"v1"}') -> None:
    with store.transaction() as connection:
        connection.execute(
            "INSERT INTO audit_events "
            "(event_type, entity_type, entity_id, payload_json, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            ("REGISTER", "model", 1, payload, "2026-01-01T00:00:00Z"),
        )


@pytest.fixture
def ledger(tmp_path: Path) -> tuple[Path, Store]:
    path = tmp_path / "audit.db"
    store = Store(path)
    append(store)
    append(store, '{"version":"v2"}')
    yield path, store
    store.connection.close()


def test_checkpoint_stable_and_append_safe(ledger):
    path, store = ledger
    original = checkpoint(path)
    assert original == checkpoint(path)
    append(store, '{"version":"v3"}')
    assert verify(path, original)
    assert checkpoint(path) != original


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE audit_events SET payload_json = '{}' WHERE id = 1",
        "UPDATE audit_events SET created_at = 'forged' WHERE id = 2",
        "DELETE FROM audit_events WHERE id = 1",
        "DELETE FROM audit_events WHERE id = 2",
        "DELETE FROM audit_events",
        "UPDATE audit_events SET id = 10 WHERE id = 1",
    ],
)
def test_privileged_tampering_detected(ledger, sql):
    path, store = ledger
    original = checkpoint(path)
    with store.transaction() as connection:
        connection.execute("DROP TRIGGER audit_events_no_update")
        connection.execute("DROP TRIGGER audit_events_no_delete")
        connection.execute(sql)
    assert not verify(path, original)


def test_cli_and_checkpoint_not_overwritten(ledger, tmp_path, capsys):
    path, _ = ledger
    output = tmp_path / "checkpoint.json"
    assert main(["create", str(path), str(output)]) == 0
    original = output.read_bytes()
    assert main(["create", str(path), str(output)]) == 1
    assert output.read_bytes() == original
    assert main(["verify", str(path), str(output)]) == 0
    assert "MATCH:" in capsys.readouterr().out
    forged = json.loads(original)
    forged["head_sha256"] = "0" * 64
    output.write_text(json.dumps(forged))
    assert main(["verify", str(path), str(output)]) == 1


def test_missing_database_is_not_created(tmp_path):
    missing = tmp_path / "missing.db"
    assert main(["create", str(missing), str(tmp_path / "out.json")]) == 1
    assert not missing.exists()


def test_invalid_and_empty_checkpoint(ledger, tmp_path):
    path, _ = ledger
    with pytest.raises(ValueError):
        verify(path, {"format": "wrong"})
    empty = tmp_path / "empty.db"
    store = Store(empty)
    try:
        with pytest.raises(ValueError, match="empty"):
            checkpoint(empty)
    finally:
        store.connection.close()
