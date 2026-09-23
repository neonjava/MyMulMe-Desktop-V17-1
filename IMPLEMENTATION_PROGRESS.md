# Issue #1 implementation

Delivery loop: reproduce, implement, isolated tests, independent review, fix, commit, push.

## Milestones
- [x] Baseline: isolated regression tests, production data preserved.
- [x] Browsing: image fit, media access, navigation, drive status, admin controls (isolated browser tests).
- [x] People: threshold retrieval, face evidence, distinct-face AND, saved corrections, pagination (thresholds remain uncalibrated).
- [x] Face/hybrid top-K removal: the admin UI and direct face/hybrid APIs page through all qualifying indexed photos; uploaded references use a 15-minute administrator-only session. Participant approval also scans the full catalog.
- [x] Organization: optional events/tags/notes/dates, consented upload GPS, exact duplicate linking.
- [x] Scene evidence foundation: bounded OCR indexing and an on-demand, selected-person region similarity check. Action and logo claims remain unverified.
- [ ] Release accuracy: real-image face precision/recall evaluation needs a representative labeled identity set. Migration and restore rehearsals passed.

## Ownership
- Coordinator: DB and API integration, metadata, review, commits.
- Portal agent: participant navigation, media, camera guidance.
- Search agent: identity retrieval, evidence, saved references and corrections.
- UI agent: admin layout, face selection, image fitting and themes.

## Baseline findings
- Existing face retrieval truncates results; gallery and authorization use different limits.
- Browser fixtures simulate embeddings and cannot establish recognition precision.
- Production integrity test used the writable DB constructor; do not run against production until repaired.
- WhatsApp is on hold. No automated face score is a probability or a 100% identity guarantee.

## Verification
- Full suite: 82 tests passed in 44.9 seconds, including five isolated Firefox browser tests. Targeted backend tests cover media, metadata, OCR, search, and drive access.
- Participant upload metadata, date fallback (user -> EXIF -> upload), GPS consent requirement, and SHA256 duplicate grouping verified.
- Scene evidence queue with bounded capacity, job deduplication, cancellation, and candidate-scoped OCR search verified.
- OCR text filtering runs before people-search pagination and reports that unindexed photos are excluded.
- Live app served `/` and `/admin` with HTTP 200; anonymous `/api/drive/status` correctly returned 403. Identified SanDisk UUID `B02F-454F` was mounted and resolved to its photo folder.
- Live model prewarm completed on CUDA. The local Tesseract OCR queue was exercised with isolated fixtures. A small private hard-negative face audit found clear false positives at cosine 0.42; private gallery delivery and media authorization now require at least 0.65. The 16 labeled pairs are intentionally non-representative and cannot establish production precision or recall.
- A read-only production snapshot rehearsal passed with 24,027 photos, 209,159 faces, 24,027 semantic vectors and SQLite integrity `ok` before migration and after restored-copy verification. Run `python -m tools.rehearse_migration --db data/mymulme.db` to repeat; it leaves the source DB untouched.
- Full suite: 96 tests passed, including browser tests and administrator-only selected-person region evidence checks. Region similarity is ranking evidence, not action/logo verification. The configured drive was mounted at the latest server startup; recognition accuracy still needs a representative labeled evaluation set.
- Current regression coverage includes 122 qualifying photos across three browser pages for both uploaded face and hybrid searches, plus direct face/hybrid API page-three checks. A slideshow URL regression guards against the former `/api/photos/undefined/file` loop. Hybrid requires both a face match and whole-photo semantic score at least 0.10; this threshold is operational, not calibrated identity or action certainty.
- Antigravity's final prompt asked for drive checking/mounting and log monitoring. The drive control now checks only the configured UUID; startup leaves mounting to the explicit admin control. Live logs have no new application exception after startup.
