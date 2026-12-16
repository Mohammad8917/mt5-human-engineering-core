from __future__ import annotations

import numpy as np
import pytest

from mt5_human_engineering_core.evidence import (
    EvidenceError,
    EvidenceKind,
    EvidenceStore,
)


def image(value: int = 17) -> np.ndarray:
    return np.full((18, 24, 3), value, dtype=np.uint8)


def test_save_read_and_integrity_metadata_round_trip(tmp_path) -> None:
    store = EvidenceStore(tmp_path)
    source = image()
    record = store.save(source, kind=EvidenceKind.BEFORE_OPERATION, captured_at=100.0)
    source[:] = 99

    restored = store.read(record.evidence_id)
    assert np.array_equal(restored, image())
    assert record.size_bytes > 0
    assert len(record.sha256) == 64
    assert store.get_record(record.evidence_id).kind is EvidenceKind.BEFORE_OPERATION


def test_read_fails_closed_when_evidence_is_modified(tmp_path) -> None:
    store = EvidenceStore(tmp_path)
    record = store.save(image(), kind=EvidenceKind.INCIDENT, captured_at=100.0)
    path = tmp_path / record.relative_path
    path.write_bytes(path.read_bytes() + b"tampered")

    with pytest.raises(EvidenceError, match="size mismatch"):
        store.read(record.evidence_id)


def test_cleanup_defaults_to_dry_run_and_only_targets_expired_temporary(
    tmp_path,
) -> None:
    store = EvidenceStore(tmp_path)
    temporary = store.save(image(1), kind=EvidenceKind.TEMPORARY, captured_at=10.0)
    operation = store.save(image(2), kind=EvidenceKind.BEFORE_OPERATION, captured_at=10.0)
    incident = store.save(image(3), kind=EvidenceKind.INCIDENT, captured_at=10.0)
    pinned = store.save(image(4), kind=EvidenceKind.TEMPORARY, captured_at=10.0)
    store.pin(pinned.evidence_id)
    linked = store.save(image(5), kind=EvidenceKind.TEMPORARY, captured_at=10.0)
    store.link(linked.evidence_id, owner_type="report", owner_id="report-42")

    plan = store.cleanup_expired(max_age_seconds=50.0, now=100.0)
    assert plan.candidate_ids == (temporary.evidence_id,)
    assert plan.deleted_ids == ()
    assert np.array_equal(store.read(temporary.evidence_id), image(1))
    assert np.array_equal(store.read(operation.evidence_id), image(2))
    assert np.array_equal(store.read(incident.evidence_id), image(3))
    assert np.array_equal(store.read(pinned.evidence_id), image(4))
    assert np.array_equal(store.read(linked.evidence_id), image(5))


def test_cleanup_deletes_only_unlinked_unpinned_expired_temporary(tmp_path) -> None:
    store = EvidenceStore(tmp_path)
    eligible = store.save(image(), kind=EvidenceKind.TEMPORARY, captured_at=10.0)
    protected = store.save(image(8), kind=EvidenceKind.AFTER_OPERATION, captured_at=10.0)

    result = store.cleanup_expired(
        max_age_seconds=50.0,
        now=100.0,
        dry_run=False,
    )

    assert result.candidate_ids == (eligible.evidence_id,)
    assert result.deleted_ids == (eligible.evidence_id,)
    with pytest.raises(KeyError):
        store.get_record(eligible.evidence_id)
    assert np.array_equal(store.read(protected.evidence_id), image(8))


def test_link_prevents_cleanup_until_explicitly_unlinked(tmp_path) -> None:
    store = EvidenceStore(tmp_path)
    record = store.save(image(), kind=EvidenceKind.TEMPORARY, captured_at=10.0)
    store.link(record.evidence_id, owner_type="operation", owner_id="op-1")

    assert store.cleanup_expired(max_age_seconds=50.0, now=100.0).candidate_ids == ()

    store.unlink(record.evidence_id, owner_type="operation", owner_id="op-1")
    assert store.cleanup_expired(max_age_seconds=50.0, now=100.0).candidate_ids == (
        record.evidence_id,
    )


@pytest.mark.parametrize("age", [0.0, -1.0, float("inf"), float("nan")])
def test_cleanup_rejects_invalid_retention_age(tmp_path, age: float) -> None:
    store = EvidenceStore(tmp_path)
    with pytest.raises(ValueError, match="max_age_seconds"):
        store.cleanup_expired(max_age_seconds=age)


@pytest.mark.parametrize("dry_run", [None, 0, 1, "false"])
def test_cleanup_rejects_non_boolean_dry_run(tmp_path, dry_run: object) -> None:
    store = EvidenceStore(tmp_path)
    with pytest.raises(TypeError, match="dry_run"):
        store.cleanup_expired(max_age_seconds=1.0, dry_run=dry_run)  # type: ignore[arg-type]


def test_store_rejects_path_traversal_in_tampered_index(tmp_path) -> None:
    import sqlite3

    store = EvidenceStore(tmp_path)
    record = store.save(image(), kind=EvidenceKind.INCIDENT, captured_at=100.0)
    connection = sqlite3.connect(tmp_path / "evidence.sqlite3")
    try:
        connection.execute(
            "UPDATE evidence SET relative_path = ? WHERE evidence_id = ?",
            ("../../outside.png", record.evidence_id),
        )
        connection.commit()
    finally:
        connection.close()

    with pytest.raises(EvidenceError, match="unsafe evidence path"):
        store.read(record.evidence_id)


def test_store_recovers_interrupted_cleanup_after_atomic_rename(tmp_path) -> None:
    import os
    import sqlite3

    store = EvidenceStore(tmp_path)
    record = store.save(image(), kind=EvidenceKind.TEMPORARY, captured_at=10.0)
    source = tmp_path / record.relative_path
    trash = tmp_path / ".trash" / f"{record.evidence_id}.png"
    os.replace(source, trash)
    connection = sqlite3.connect(tmp_path / "evidence.sqlite3")
    try:
        connection.execute(
            "UPDATE evidence SET state = 'deleting' WHERE evidence_id = ?",
            (record.evidence_id,),
        )
        connection.commit()
    finally:
        connection.close()

    recovered = EvidenceStore(tmp_path)
    with pytest.raises(KeyError):
        recovered.get_record(record.evidence_id)
    assert not trash.exists()


def test_link_is_serialized_against_cleanup_across_store_instances(tmp_path) -> None:
    import sqlite3
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from time import sleep

    first = EvidenceStore(tmp_path)
    second = EvidenceStore(tmp_path)
    record = first.save(image(), kind=EvidenceKind.TEMPORARY, captured_at=10.0)
    connection = sqlite3.connect(tmp_path / "evidence.sqlite3", timeout=10.0)
    connection.execute("BEGIN IMMEDIATE")
    started = Event()

    def create_link() -> None:
        started.set()
        second.link(record.evidence_id, owner_type="report", owner_id="racing-report")

    try:
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(create_link)
            assert started.wait(timeout=2.0)
            # Let the worker reach its SQLite transaction while this connection
            # owns the write reservation. A correct BEGIN IMMEDIATE must wait.
            sleep(0.05)
            connection.execute(
                "UPDATE evidence SET state = 'deleting' WHERE evidence_id = ?",
                (record.evidence_id,),
            )
            connection.commit()
            with pytest.raises(KeyError):
                future.result(timeout=5.0)
    finally:
        connection.close()

    connection = sqlite3.connect(tmp_path / "evidence.sqlite3")
    try:
        row = connection.execute(
            "SELECT state FROM evidence WHERE evidence_id = ?",
            (record.evidence_id,),
        ).fetchone()
        links = connection.execute(
            "SELECT COUNT(*) FROM evidence_links WHERE evidence_id = ?",
            (record.evidence_id,),
        ).fetchone()
    finally:
        connection.close()

    assert row == ("deleting",)
    assert links == (0,)


@pytest.mark.parametrize(
    "invalid",
    [
        np.zeros((12, 12), dtype=np.uint8),
        np.zeros((12, 12, 4), dtype=np.uint8),
        np.zeros((0, 12, 3), dtype=np.uint8),
    ],
)
def test_save_rejects_invalid_image_shape(invalid: np.ndarray, tmp_path) -> None:
    with pytest.raises(ValueError, match="image"):
        EvidenceStore(tmp_path).save(invalid, kind=EvidenceKind.INCIDENT)


@pytest.mark.parametrize("captured_at", [True, -1.0, float("inf"), float("nan"), "100"])
def test_save_rejects_invalid_capture_timestamp(tmp_path, captured_at: object) -> None:
    with pytest.raises(ValueError, match="captured_at"):
        EvidenceStore(tmp_path).save(
            image(),
            kind=EvidenceKind.INCIDENT,
            captured_at=captured_at,  # type: ignore[arg-type]
        )


def test_save_rejects_unknown_evidence_kind(tmp_path) -> None:
    with pytest.raises(TypeError, match="EvidenceKind"):
        EvidenceStore(tmp_path).save(image(), kind="incident")  # type: ignore[arg-type]


def test_save_fails_closed_when_png_encoding_fails(tmp_path, monkeypatch) -> None:
    import mt5_human_engineering_core.evidence as evidence_module

    monkeypatch.setattr(evidence_module.cv2, "imencode", lambda *_: (False, None))
    with pytest.raises(EvidenceError, match="could not encode"):
        EvidenceStore(tmp_path).save(image(), kind=EvidenceKind.INCIDENT)


def test_save_removes_temporary_file_when_atomic_replace_fails(tmp_path, monkeypatch) -> None:
    import mt5_human_engineering_core.evidence as evidence_module

    store = EvidenceStore(tmp_path)

    def fail_replace(source, target) -> None:
        raise OSError("disk rename failed")

    monkeypatch.setattr(evidence_module.os, "replace", fail_replace)
    with pytest.raises(OSError, match="rename failed"):
        store.save(image(), kind=EvidenceKind.INCIDENT)
    assert list((tmp_path / "evidence").glob("*.tmp")) == []


def test_read_detects_digest_mismatch_and_missing_file(tmp_path) -> None:
    store = EvidenceStore(tmp_path)
    record = store.save(image(), kind=EvidenceKind.INCIDENT, captured_at=1.0)
    path = tmp_path / record.relative_path
    payload = path.read_bytes()
    path.write_bytes(payload[:-1] + bytes([payload[-1] ^ 1]))
    with pytest.raises(EvidenceError, match="SHA-256"):
        store.read(record.evidence_id)
    path.unlink()
    with pytest.raises(EvidenceError, match="unavailable"):
        store.read(record.evidence_id)


def test_read_rejects_undecodable_payload(tmp_path, monkeypatch) -> None:
    import mt5_human_engineering_core.evidence as evidence_module

    store = EvidenceStore(tmp_path)
    record = store.save(image(), kind=EvidenceKind.INCIDENT, captured_at=1.0)
    monkeypatch.setattr(evidence_module.cv2, "imdecode", lambda *_: None)
    with pytest.raises(EvidenceError, match="cannot be decoded"):
        store.read(record.evidence_id)


def test_missing_record_pin_and_link_fail_closed(tmp_path) -> None:
    store = EvidenceStore(tmp_path)
    with pytest.raises(KeyError):
        store.get_record("missing")
    with pytest.raises(KeyError):
        store.pin("missing")
    with pytest.raises(KeyError):
        store.link("missing", owner_type="report", owner_id="r1")
    for owner_type, owner_id in (("", "r1"), ("report", " ")):
        with pytest.raises(ValueError, match="non-empty"):
            store.link("missing", owner_type=owner_type, owner_id=owner_id)


def test_link_is_idempotent_and_unlink_is_safe_for_missing_owner(tmp_path) -> None:
    store = EvidenceStore(tmp_path)
    record = store.save(image(), kind=EvidenceKind.TEMPORARY, captured_at=1.0)
    store.link(record.evidence_id, owner_type="report", owner_id="r1")
    store.link(record.evidence_id, owner_type="report", owner_id="r1")
    store.unlink(record.evidence_id, owner_type="report", owner_id="absent")
    assert store.cleanup_expired(max_age_seconds=1.0, now=10.0).candidate_ids == ()


def test_cleanup_rejects_invalid_now_and_age_types(tmp_path) -> None:
    store = EvidenceStore(tmp_path)
    with pytest.raises(ValueError, match="max_age_seconds"):
        store.cleanup_expired(max_age_seconds=True)
    with pytest.raises(ValueError, match="captured_at"):
        store.cleanup_expired(max_age_seconds=1.0, now=float("nan"))


def test_cleanup_rolls_back_deleting_state_when_rename_fails(tmp_path, monkeypatch) -> None:
    import mt5_human_engineering_core.evidence as evidence_module

    store = EvidenceStore(tmp_path)
    record = store.save(image(), kind=EvidenceKind.TEMPORARY, captured_at=1.0)

    def fail_replace(source, target) -> None:
        raise OSError("rename failed")

    monkeypatch.setattr(evidence_module.os, "replace", fail_replace)
    with pytest.raises(OSError, match="rename failed"):
        store.cleanup_expired(max_age_seconds=1.0, now=10.0, dry_run=False)
    assert store.get_record(record.evidence_id).evidence_id == record.evidence_id
    assert (tmp_path / record.relative_path).exists()


def test_startup_restores_deleting_row_when_source_file_survives(tmp_path) -> None:
    import sqlite3

    store = EvidenceStore(tmp_path)
    record = store.save(image(), kind=EvidenceKind.TEMPORARY, captured_at=1.0)
    with sqlite3.connect(tmp_path / "evidence.sqlite3") as connection:
        connection.execute(
            "UPDATE evidence SET state = 'deleting' WHERE evidence_id = ?",
            (record.evidence_id,),
        )
    recovered = EvidenceStore(tmp_path)
    assert recovered.get_record(record.evidence_id).evidence_id == record.evidence_id


def test_startup_fails_when_deleting_record_has_no_file(tmp_path) -> None:
    import sqlite3

    store = EvidenceStore(tmp_path)
    record = store.save(image(), kind=EvidenceKind.TEMPORARY, captured_at=1.0)
    (tmp_path / record.relative_path).unlink()
    with sqlite3.connect(tmp_path / "evidence.sqlite3") as connection:
        connection.execute(
            "UPDATE evidence SET state = 'deleting' WHERE evidence_id = ?",
            (record.evidence_id,),
        )
    with pytest.raises(EvidenceError, match="neither source nor trash"):
        EvidenceStore(tmp_path)


def test_validate_image_rejects_non_array_type() -> None:
    with pytest.raises(TypeError, match="NumPy ndarray"):
        EvidenceStore._validate_image("not an ndarray")  # type: ignore[arg-type]


def test_read_missing_record_fails_closed(tmp_path) -> None:
    with pytest.raises(KeyError, match="missing"):
        EvidenceStore(tmp_path).read("missing")


def test_cleanup_skips_candidate_that_changes_state_before_claim(tmp_path) -> None:
    import sqlite3

    store = EvidenceStore(tmp_path)
    record = store.save(image(), kind=EvidenceKind.TEMPORARY, captured_at=1.0)
    with sqlite3.connect(tmp_path / "evidence.sqlite3") as connection:
        connection.execute(
            """
            CREATE TRIGGER suppress_cleanup_claim
            BEFORE UPDATE OF state ON evidence
            WHEN OLD.evidence_id = ? AND NEW.state = 'deleting'
            BEGIN
                SELECT RAISE(IGNORE);
            END
            """,
            (record.evidence_id,),
        )

    result = store.cleanup_expired(max_age_seconds=1.0, now=10.0, dry_run=False)

    assert result.candidate_ids == (record.evidence_id,)
    assert result.deleted_ids == ()
    assert store.get_record(record.evidence_id).evidence_id == record.evidence_id
    assert (tmp_path / record.relative_path).is_file()


def test_cleanup_restores_source_after_move_then_failure(tmp_path, monkeypatch) -> None:
    import mt5_human_engineering_core.evidence as evidence_module

    store = EvidenceStore(tmp_path)
    record = store.save(image(), kind=EvidenceKind.TEMPORARY, captured_at=1.0)
    source = tmp_path / record.relative_path
    trash = tmp_path / ".trash" / f"{record.evidence_id}.png"
    real_replace = evidence_module.os.replace
    failed = False

    def move_then_fail(origin, destination) -> None:
        nonlocal failed
        real_replace(origin, destination)
        if destination == trash and not failed:
            failed = True
            raise OSError("failure after moving evidence to trash")

    monkeypatch.setattr(evidence_module.os, "replace", move_then_fail)

    with pytest.raises(OSError, match="after moving"):
        store.cleanup_expired(max_age_seconds=1.0, now=10.0, dry_run=False)

    assert failed
    assert source.is_file()
    assert not trash.exists()
    assert store.get_record(record.evidence_id).evidence_id == record.evidence_id


def test_cleanup_preserves_trash_after_index_deletion_and_recovers_orphan(
    tmp_path, monkeypatch
) -> None:
    from pathlib import Path

    store = EvidenceStore(tmp_path)
    record = store.save(image(), kind=EvidenceKind.TEMPORARY, captured_at=1.0)
    trash = tmp_path / ".trash" / f"{record.evidence_id}.png"
    original_unlink = Path.unlink

    def fail_trash_unlink(path, *args, **kwargs) -> None:
        if path == trash:
            raise OSError("trash unlink interrupted")
        original_unlink(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", fail_trash_unlink)

    with pytest.raises(OSError, match="trash unlink interrupted"):
        store.cleanup_expired(max_age_seconds=1.0, now=10.0, dry_run=False)

    assert trash.is_file()
    with pytest.raises(KeyError):
        store.get_record(record.evidence_id)

    monkeypatch.setattr(Path, "unlink", original_unlink)
    EvidenceStore(tmp_path)
    assert not trash.exists()
