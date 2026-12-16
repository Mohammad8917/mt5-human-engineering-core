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

## Not yet accepted for production

CI tests use a fake camera and deterministic arrays. They prove adapter
contracts, deduplication behavior, bounded-buffer behavior, and memory
ownership; they do not prove real monitor capture. Controlled Windows testing
is still required for MT5 visibility/occlusion/minimize behavior, multi-monitor
selection, display changes, sustained FPS, CPU/memory use, and start/stop
recovery.

Evidence retention, before/after operation snapshots, incident pinning,
durable manifests, and safe age/size-based cleanup are separate capabilities.
They must be implemented so that evidence referenced by a report or database
record is never deleted by temporary-buffer cleanup.
