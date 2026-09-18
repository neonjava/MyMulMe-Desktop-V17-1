# Search repair verification — 2026-09-18

Fixed system-Python launch drift: run_web.py reexecutes using the permanent project .venv when available. This environment currently inherits system packages; it is not a fully isolated reproducible installation.

Corrected the Transformers compatibility alias to the symmetric image/text contrastive loss. Added JSON backend error responses, a missing-dependency regression test, and consistent frontend parsing that does not expose raw JSON.parse errors.

Verified locally:
- Existing complete suite: 25 passed (including Selenium browser tests).
- New missing-dependency JSON regression: 1 passed.
- JavaScript syntax check passed.
- Real Jina text inference: finite 1024-dimensional vector.
- Real InsightFace detection: astronaut reference detected successfully, CPUExecutionProvider.
- Live semantic search: presentation query returned three real photo records.
- Live face upload: reference matched photo 1 at similarity 1.0.
- Live library-reference hybrid: returned ranked astronaut photos.

Run: ./run.sh web (or .venv/bin/python run_web.py).
URL: http://127.0.0.1:8000
External original-photo drive was offline during verification; cached thumbnails remain available. Existing indexes were not regenerated. These checks verify the exercised paths, not every possible defect.
