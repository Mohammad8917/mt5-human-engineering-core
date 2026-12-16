"""Durable screenshot evidence with guarded retention.

Only unpinned, unlinked temporary captures are eligible for age-based cleanup.
"""

from __future__ import annotations

import hashlib
import os
import sqlite3
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from enum import StrEnum
from math import isfinite
from pathlib import Path
from threading import RLock

import cv2
import numpy as np


class EvidenceError(RuntimeError):
    """Raised when evidence cannot be safely stored or verified."""


class EvidenceKind(StrEnum):
    TEMPORARY = "temporary"
    BEFORE_OPERATION = "before_operation"
    AFTER_OPERATION = "after_operation"
    INCIDENT = "incident"
    PINNED = "pinned"


@dataclass(frozen=True, slots=True)
class EvidenceRecord:
    evidence_id: str
    relative_path: str
    sha256: str
    size_bytes: int
    captured_at: float
    kind: EvidenceKind
    pinned: bool


@dataclass(frozen=True, slots=True)
class CleanupResult:
    candidate_ids: tuple[str, ...]
    deleted_ids: tuple[str, ...]


class EvidenceStore:
    """SQLite-indexed PNG evidence store with atomic writes and guarded cleanup.

    The store never considers operation/incident/pinned captures for automatic
    cleanup. Temporary captures must also be unpinned and unlinked from every
    external owner before they become eligible.
    """

    def __init__(self, root: str | Path) -> None:
        self._root = Path(root).expanduser().resolve()
        self._evidence_dir = self._root / "evidence"
        self._trash_dir = self._root / ".trash"
        self._db_path = self._root / "evidence.sqlite3"
        self._lock = RLock()
        self._evidence_dir.mkdir(parents=True, exist_ok=True)
        self._trash_dir.mkdir(parents=True, exist_ok=True)
        self._initialize()
        self._recover_deletions()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self._db_path, timeout=10.0)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA synchronous = FULL")
        return connection

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        connection = self._connect()
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._connection() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS evidence (
                    evidence_id TEXT PRIMARY KEY,
                    relative_path TEXT NOT NULL UNIQUE,
                    sha256 TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL CHECK(size_bytes > 0),
                    captured_at REAL NOT NULL,
                    kind TEXT NOT NULL CHECK(kind IN (
                        'temporary', 'before_operation', 'after_operation',
                        'incident', 'pinned'
                    )),
                    pinned INTEGER NOT NULL DEFAULT 0 CHECK(pinned IN (0, 1)),
                    state TEXT NOT NULL DEFAULT 'active'
                        CHECK(state IN ('active', 'deleting'))
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS evidence_links (
                    evidence_id TEXT NOT NULL REFERENCES evidence(evidence_id)
                        ON DELETE RESTRICT,
                    owner_type TEXT NOT NULL,
                    owner_id TEXT NOT NULL,
                    PRIMARY KEY(evidence_id, owner_type, owner_id)
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS evidence_retention_idx "
                "ON evidence(kind, pinned, state, captured_at)"
            )

    @staticmethod
    def _validate_image(image: np.ndarray) -> None:
        if not isinstance(image, np.ndarray):
            raise TypeError("image must be a NumPy ndarray")
        if image.dtype != np.uint8 or image.ndim != 3 or image.shape[2] != 3:
            raise ValueError("image must be a uint8 BGR array with shape (height, width, 3)")
        if image.shape[0] < 1 or image.shape[1] < 1:
            raise ValueError("image dimensions must be non-zero")

    @staticmethod
    def _validate_time(value: float) -> float:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("captured_at must be a finite non-negative timestamp")
        result = float(value)
        if not isfinite(result) or result < 0:
            raise ValueError("captured_at must be a finite non-negative timestamp")
        return result

    def save(
        self,
        image: np.ndarray,
        *,
        kind: EvidenceKind,
        captured_at: float | None = None,
    ) -> EvidenceRecord:
        """Atomically persist an owned PNG and then index its integrity metadata."""
        self._validate_image(image)
        if not isinstance(kind, EvidenceKind):
            raise TypeError("kind must be an EvidenceKind")
        timestamp = self._validate_time(time.time() if captured_at is None else captured_at)
        ok, encoded = cv2.imencode(".png", np.ascontiguousarray(image))
        if not ok:
            raise EvidenceError("OpenCV could not encode the evidence image")
        payload = encoded.tobytes()
        evidence_id = uuid.uuid4().hex
        relative_path = f"evidence/{evidence_id}.png"
        target = self._root / relative_path
        temporary = self._evidence_dir / f".{evidence_id}.tmp"
        digest = hashlib.sha256(payload).hexdigest()

        with self._lock:
            try:
                with temporary.open("xb") as stream:
                    stream.write(payload)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(temporary, target)
                with self._connection() as connection:
                    connection.execute(
                        """
                        INSERT INTO evidence(
                            evidence_id, relative_path, sha256, size_bytes,
                            captured_at, kind, pinned, state
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, 'active')
                        """,
                        (
                            evidence_id,
                            relative_path,
                            digest,
                            len(payload),
                            timestamp,
                            kind.value,
                            int(kind is EvidenceKind.PINNED),
                        ),
                    )
            except Exception:
                temporary.unlink(missing_ok=True)
                # If indexing fails after the atomic rename, retain the orphaned
                # file for recovery; never delete potentially valuable evidence.
                raise
            return EvidenceRecord(
                evidence_id,
                relative_path,
                digest,
                len(payload),
                timestamp,
                kind,
                kind is EvidenceKind.PINNED,
            )

    def _record_path(self, evidence_id: str, relative_path: str) -> Path:
        expected = f"evidence/{evidence_id}.png"
        if relative_path != expected:
            raise EvidenceError(f"unsafe evidence path in index: {evidence_id}")
        return self._evidence_dir / f"{evidence_id}.png"

    def get_record(self, evidence_id: str) -> EvidenceRecord:
        with self._lock, self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM evidence WHERE evidence_id = ? AND state = 'active'",
                (evidence_id,),
            ).fetchone()
        if row is None:
            raise KeyError(evidence_id)
        self._record_path(row["evidence_id"], row["relative_path"])
        return EvidenceRecord(
            row["evidence_id"],
            row["relative_path"],
            row["sha256"],
            row["size_bytes"],
            row["captured_at"],
            EvidenceKind(row["kind"]),
            bool(row["pinned"]),
        )

    def read(self, evidence_id: str) -> np.ndarray:
        """Read and verify evidence while excluding concurrent cleanup writers."""
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT * FROM evidence WHERE evidence_id = ? AND state = 'active'",
                (evidence_id,),
            ).fetchone()
            if row is None:
                raise KeyError(evidence_id)
            path = self._record_path(row["evidence_id"], row["relative_path"])
            try:
                payload = path.read_bytes()
            except OSError as exc:
                raise EvidenceError(
                    f"evidence file is unavailable: {evidence_id}"
                ) from exc
            if len(payload) != row["size_bytes"]:
                raise EvidenceError(f"evidence size mismatch: {evidence_id}")
            if hashlib.sha256(payload).hexdigest() != row["sha256"]:
                raise EvidenceError(f"evidence SHA-256 mismatch: {evidence_id}")
            decoded = cv2.imdecode(
                np.frombuffer(payload, dtype=np.uint8), cv2.IMREAD_COLOR
            )
            if decoded is None:
                raise EvidenceError(f"evidence image cannot be decoded: {evidence_id}")
            return decoded

    def pin(self, evidence_id: str) -> None:
        with self._lock, self._connection() as connection:
            cursor = connection.execute(
                "UPDATE evidence SET pinned = 1 WHERE evidence_id = ? AND state = 'active'",
                (evidence_id,),
            )
            if cursor.rowcount != 1:
                raise KeyError(evidence_id)

    def link(self, evidence_id: str, *, owner_type: str, owner_id: str) -> None:
        """Protect evidence while a report, operation, or incident references it."""
        if not owner_type.strip() or not owner_id.strip():
            raise ValueError("owner_type and owner_id must be non-empty")
        with self._lock, self._connection() as connection:
            # Acquire the SQLite write reservation before checking state. This
            # serializes link creation against cleanup across store instances.
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT state FROM evidence WHERE evidence_id = ?", (evidence_id,)
            ).fetchone()
            if row is None or row["state"] != "active":
                raise KeyError(evidence_id)
            connection.execute(
                "INSERT OR IGNORE INTO evidence_links(evidence_id, owner_type, owner_id) "
                "VALUES (?, ?, ?)",
                (evidence_id, owner_type, owner_id),
            )

    def unlink(self, evidence_id: str, *, owner_type: str, owner_id: str) -> None:
        with self._lock, self._connection() as connection:
            connection.execute(
                "DELETE FROM evidence_links WHERE evidence_id = ? "
                "AND owner_type = ? AND owner_id = ?",
                (evidence_id, owner_type, owner_id),
            )

    def cleanup_expired(
        self,
        *,
        max_age_seconds: float,
        now: float | None = None,
        dry_run: bool = True,
    ) -> CleanupResult:
        """Plan or perform cleanup of expired, unlinked temporary evidence.

        Dry-run is the default. Deletion uses a recoverable rename-to-trash
        protocol so a process interruption cannot silently erase the index.
        """
        if not isinstance(dry_run, bool):
            raise TypeError("dry_run must be a bool")
        if isinstance(max_age_seconds, bool) or not isinstance(max_age_seconds, (int, float)):
            raise ValueError("max_age_seconds must be finite and positive")
        age = float(max_age_seconds)
        if not isfinite(age) or age <= 0:
            raise ValueError("max_age_seconds must be finite and positive")
        current = self._validate_time(time.time() if now is None else now)
        cutoff = current - age
        with self._lock:
            with self._connection() as connection:
                rows = connection.execute(
                    """
                    SELECT e.evidence_id, e.relative_path
                    FROM evidence AS e
                    WHERE e.kind = 'temporary'
                      AND e.pinned = 0
                      AND e.state = 'active'
                      AND e.captured_at < ?
                      AND NOT EXISTS (
                          SELECT 1 FROM evidence_links AS l
                          WHERE l.evidence_id = e.evidence_id
                      )
                    ORDER BY e.captured_at ASC, e.evidence_id ASC
                    """,
                    (cutoff,),
                ).fetchall()
            candidates = tuple(row["evidence_id"] for row in rows)
            if dry_run:
                return CleanupResult(candidates, ())

            deleted: list[str] = []
            for row in rows:
                evidence_id = row["evidence_id"]
                source = self._record_path(evidence_id, row["relative_path"])
                trash = self._trash_dir / f"{evidence_id}.png"
                with self._connection() as connection:
                    connection.execute("BEGIN IMMEDIATE")
                    cursor = connection.execute(
                        """
                        UPDATE evidence SET state = 'deleting'
                        WHERE evidence_id = ? AND state = 'active'
                          AND kind = 'temporary' AND pinned = 0
                          AND NOT EXISTS (
                              SELECT 1 FROM evidence_links
                              WHERE evidence_id = ?
                          )
                        """,
                        (evidence_id, evidence_id),
                    )
                    if cursor.rowcount != 1:
                        connection.rollback()
                        continue
                    connection.commit()
                index_deleted = False
                try:
                    os.replace(source, trash)
                    with self._connection() as connection:
                        connection.execute(
                            "DELETE FROM evidence WHERE evidence_id = ? AND state = 'deleting'",
                            (evidence_id,),
                        )
                    index_deleted = True
                    trash.unlink(missing_ok=True)
                    deleted.append(evidence_id)
                except Exception:
                    # Once the row is deleted, leave trash for startup recovery.
                    if not index_deleted:
                        if trash.exists() and not source.exists():
                            os.replace(trash, source)
                        with self._connection() as connection:
                            connection.execute(
                                "UPDATE evidence SET state = 'active' "
                                "WHERE evidence_id = ? AND state = 'deleting'",
                                (evidence_id,),
                            )
                    raise
            return CleanupResult(candidates, tuple(deleted))

    def _recover_deletions(self) -> None:
        """Complete interrupted deletions or restore their original files."""
        with self._lock, self._connection() as connection:
            rows = connection.execute(
                "SELECT evidence_id, relative_path FROM evidence WHERE state = 'deleting'"
            ).fetchall()
            for row in rows:
                evidence_id = row["evidence_id"]
                source = self._record_path(evidence_id, row["relative_path"])
                trash = self._trash_dir / f"{evidence_id}.png"
                if trash.exists():
                    connection.execute(
                        "DELETE FROM evidence WHERE evidence_id = ? AND state = 'deleting'",
                        (evidence_id,),
                    )
                    connection.commit()
                    trash.unlink(missing_ok=True)
                elif source.exists():
                    connection.execute(
                        "UPDATE evidence SET state = 'active' WHERE evidence_id = ?",
                        (evidence_id,),
                    )
                    connection.commit()
                else:
                    raise EvidenceError(
                        f"interrupted deletion has neither source nor trash file: {evidence_id}"
                    )
            # A trash file without a deleting database row means the row deletion
            # committed before a process interruption; it is safe to finish unlinking.
            for orphan in self._trash_dir.glob("*.png"):
                orphan.unlink(missing_ok=True)
