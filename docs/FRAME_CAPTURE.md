# Desktop capture and frame admission

## Selected upstream implementation

The capture backend is the pinned upstream DXcam distribution (dxcam 0.3.0).
The application adapter uses its public create, start, get_latest_frame,
stop, and release APIs. It requests BGR frames and starts with video_mode=False,
so the capture loop does not synthesize repeated frames when no new desktop
frame is presented.

DXcam owns its own fixed-size ring buffer. The application does not mutate or
attempt to delete entries from that private buffer. It reads a copied latest
frame and applies admission/deduplication in its own bounded FrameBuffer.

## Duplicate policy

The current policy is exact pixel equality using OpenCV's NORM_INF metric.
A frame is rejected only when its dimensions and every channel value match
the preceding source frame. A one-pixel change is retained. No perceptual
hash, lossy threshold, OCR text, or approximate similarity rule is used;
those could discard meaningful chart or UI changes.

The application buffer is bounded. When full, its oldest temporary packet is
evicted and the eviction counter increments. This buffer is transient memory,
not the evidence archive. Clearing it must never be treated as deleting
persisted evidence.

## Ownership and ordering

- DXcam is called with copy=True; the adapter makes an additional owned
  contiguous copy at its boundary.
- The application buffer copies frames on ingress, stores its own copy, and
  returns copies in snapshots.
- Timestamps must be finite and non-negative, and must not move backwards.
- The frame sequence advances only when a non-duplicate frame is admitted.
- DXcam lifecycle operations are explicit; release is idempotent.


## Durable evidence and retention

`EvidenceStore` writes PNG screenshots to a dedicated evidence directory and
indexes their SHA-256, byte length, capture timestamp, kind, and relative path
in a local SQLite database. The image is first written to a same-volume
temporary file, flushed, and atomically renamed before the database row is
inserted. If indexing fails after the rename, the unindexed image is retained
rather than deleted.

Supported evidence kinds are temporary, before-operation, after-operation,
incident, and pinned. Automatic retention considers only expired temporary
records. Before/after-operation, incident, and pinned records are excluded
regardless of age. A temporary record is also excluded while pinned or linked
to an owner such as a report or operation.

`cleanup_expired` is dry-run by default. Destructive cleanup requires an
explicit `dry_run=False` call. Link creation acquires a SQLite `BEGIN IMMEDIATE`
write reservation before checking that a record is active; cleanup uses the
same serialization point and rechecks pin/link state when marking a record for
deletion. Evidence reads also hold a write reservation while verifying and
decoding the file, preventing another store instance from moving it to trash
mid-read. Deletion uses a database state transition and same-volume rename
into a private trash directory; interrupted deletions are reconciled on the
next store initialization. Evidence reads verify both the recorded byte
length and SHA-256 before decoding.

This first retention implementation is age-based. A disk-quota policy,
orphan-file reconciliation for a crash between image rename and database
insertion, and integration with the project's eventual report/operation
database remain outstanding. Callers must create evidence links for every
external reference; the store cannot infer references it has not been told
about. No live MT5 evidence capture has yet been demonstrated.

## Not yet accepted for production

CI tests use a fake camera and deterministic arrays. They prove adapter
contracts, deduplication behavior, bounded-buffer behavior, and memory
ownership; they do not prove real monitor capture. Controlled Windows testing
is still required for MT5 visibility/occlusion/minimize behavior, multi-monitor
selection, display changes, sustained FPS, CPU/memory use, and start/stop
recovery.

The durable evidence store and age-based retention guard are implemented as
an independent component. Wiring capture events and report/operation records
to this store, disk-quota enforcement, and live MT5 validation remain.
