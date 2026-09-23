# Issue #1 implementation

Delivery loop: reproduce, implement, isolated tests, independent review, fix, commit, push.

## Milestones
- [x] Baseline: isolated regression tests, production data preserved.
- [x] Browsing: image fit, media access, navigation, drive status, admin controls (isolated browser tests).
- [x] People: threshold retrieval, face evidence, distinct-face AND, saved corrections, pagination (thresholds remain uncalibrated).
- [x] Organization: optional events/tags/notes/dates, consented upload GPS, exact duplicate linking.
- [ ] Scene search: OCR evidence exists for indexed photos; action and logo grounding await model evaluation and dataset.
- [ ] Release: real-image face precision/recall evaluation, migration rehearsal, rollback evidence.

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
- Live model prewarm completed on CUDA. The local Tesseract OCR queue was exercised with isolated fixtures. No real-image face accuracy benchmark has been completed.
- Antigravity's final prompt asked for drive checking/mounting and log monitoring. The drive control now checks only the configured UUID; startup leaves mounting to the explicit admin control. Live logs have no new application exception after startup.
