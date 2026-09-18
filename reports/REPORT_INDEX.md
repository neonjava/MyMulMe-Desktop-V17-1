# MyMulMe Report Pack

Generated: 2026-09-18 (Asia/Kolkata)

This directory is the current evidence-based report pack for MyMulMe Desktop & Web V17.1. It describes the code and runtime observed on this machine. Historical reports in the repository may describe earlier states.

## Reports

1. [PROJECT_MASTER_REPORT.md](PROJECT_MASTER_REPORT.md) — purpose, features, architecture, files, data flow, APIs, operation, privacy, and limitations.
2. [AI_MODELS_RUNTIME_REPORT.md](AI_MODELS_RUNTIME_REPORT.md) — every AI/search model, revisions, vector dimensions, devices, caches, GPU/RAM behavior, and verified inference paths.
3. [DATA_AND_INDEX_REPORT.md](DATA_AND_INDEX_REPORT.md) — database integrity, indexed counts, embeddings, faces, folders, tags, notes, storage, and backup state.
4. [TEST_AND_QUALITY_REPORT.md](TEST_AND_QUALITY_REPORT.md) — test results, live smoke checks, known warnings, risks, and recommended follow-up work.
5. [SYSTEM_SNAPSHOT.json](SYSTEM_SNAPSHOT.json) — machine-readable summary for scripts or future audits.

## Existing supporting artifacts

- `IMPLEMENTATION_REPORT.md`: web implementation history and prior claims.
- `REPAIR_VERIFICATION.md`: search/runtime repair checks from 2026-09-18.
- `TEST_REPORT.md`: original project test report.
- `screenshots/`: desktop, tablet, mobile, search, slideshow, face, hybrid, indexing, and diagnostic evidence.
- `data/logs/mymulme.log`: application/model log.
- `data/logs/web_server.log`: web server log.

## Reproduce the current snapshot

```bash
cd /home/neonjava/MyMulMe-analysis/MyMulMe_Desktop_V17_1
./run.sh stats
./run.sh test
curl http://127.0.0.1:8000/api/status
nvidia-smi
```

