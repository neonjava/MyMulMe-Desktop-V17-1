# Issue #1 implementation

Delivery loop: reproduce, implement, isolated tests, independent review, fix, commit, push.

## Milestones
- [ ] Baseline: isolated regression tests, production data preserved.
- [ ] Browsing: orientation/fit, media access, navigation, drive/cache status, admin controls.
- [ ] People: complete threshold retrieval, face evidence, distinct-face AND, corrections, pagination.
- [ ] Organization: optional events/tags/notes/dates, consented upload GPS, duplicate stacks.
- [ ] Scene search: person-aware actions, OCR and grounded relationships; model evaluation required.
- [ ] Release: browser journeys, real-image evaluation, migration and rollback evidence.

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
Pending; record actual commands and outcomes here before release.
