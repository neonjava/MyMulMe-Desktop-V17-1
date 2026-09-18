# Test, Quality, Security, and Operations Report

Generated: 2026-09-18

## Latest automated verification

Command:

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q tests
```

Result: **26 passed in 22.05 seconds**, with one Starlette TestClient deprecation warning concerning `anyio.abc.BlockingPortal`.

## Test coverage by area

| Test module | Covered behavior |
|---|---|
| `test_core.py` | Metadata persistence, semantic/face/hybrid ranking, file-change invalidation. |
| `test_indexing_workflow.py` | Combined indexing, unchanged work, and cancellation. |
| `test_model_contract.py` | Pinned Jina loader contract and device policy. |
| `test_model_concurrency_and_cache.py` | Same- and cross-connection cache freshness, public coordinator concurrency, recovery, pending-work calculation, indexing outcomes. |
| `test_web.py` | Isolated API browsing, filters, metadata mutations, upload validation, bounds, error JSON, and local protections. |
| `test_browser_interactions.py` | Selenium-driven UI interaction over an isolated server/database. |
| `test_pid_safety.py` | Process identity and duplicate-instance safety. |
| `test_production_readonly.py` | Read-only production count/integrity expectations. |

## Live checks performed

- Web status endpoint returned 24,027 photos and complete index counts.
- Original-photo endpoint returned HTTP 200 after external storage was mounted.
- Semantic search returned real photo records.
- Uploaded-reference face search returned expected astronaut matches.
- Existing-library and uploaded-reference hybrid searches returned ranked results.
- Direct Jina inference returned a finite 1,024-D vector.
- Direct InsightFace inference detected a face and returned a 512-D embedding.
- JavaScript syntax validation passed.
- SQLite integrity check returned `ok`.

## Security and privacy controls observed

- Default binding is loopback-only.
- Mutation requests enforce local browser origins.
- Photos are served by database ID rather than a user-provided filesystem path.
- Uploads have byte and pixel limits, image validation, generated filenames, and cleanup.
- Indexing start validates and tracks one active job.
- Model access is serialized.
- Process stopping uses PID files and verifies process identity.
- Logs rotate and avoid embedding image bytes.

## Risks and recommendations

### High priority

1. Treat the database and backups as sensitive because they contain face embeddings and personal metadata.
2. Create an automated, timestamped SQLite-consistent backup process plus an external-photo backup policy.
3. Replace the inherited-system-package venv with a reproducible supported environment or container; document one known-good lock for Linux.
4. Add a labeled face/semantic evaluation set before using results for consequential identification or automated decisions.

### Medium priority

1. Expose actual coordinator model/device state in `/api/status`; current diagnostics can report `not loaded` while GPU memory is allocated.
2. Add structured performance telemetry for model-load time, query encoding, matrix build, retrieval, and total response latency.
3. Add health/readiness endpoints distinguishing web availability, database health, cache availability, and model readiness.
4. Add CSP/security headers and explicitly document the trust boundary if the service is ever exposed beyond localhost.
5. Add automated browser checks against current Firefox/Chromium versions in CI.

### Low priority

1. Resolve the Starlette/AnyIO test deprecation warning.
2. Clarify stale historical documentation so users know which report is authoritative.
3. Improve file-type reporting; filenames containing multiple dots make simplistic SQL extension extraction inaccurate.
4. Add retention/cleanup policy for logs, uploads, generated screenshots, and obsolete model caches.

## Reports that can be generated later

The project now has enough data to generate these additional reports when needed:

- per-query latency benchmark and GPU/CPU comparison;
- face-similarity threshold calibration using labeled pairs;
- semantic retrieval precision using labeled text/photo queries;
- duplicate/near-duplicate photo report;
- people-cluster report (requires explicit privacy approval and clustering design);
- photo timeline/event report using timestamps and metadata;
- storage growth forecast;
- failed/corrupt/missing-file inventory;
- thumbnail coverage and regeneration report;
- tag coverage/consistency report;
- index drift report comparing stored file state with mounted originals;
- dependency vulnerability/SBOM report;
- accessibility audit;
- browser compatibility matrix;
- sustained concurrency/load test;
- backup restore drill report.

These are not claimed as completed because several require labeled ground truth, additional tools, destructive test isolation, or product decisions.

