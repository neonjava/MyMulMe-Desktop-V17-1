# MyMulMe Desktop V17.1

Local, private AI photo search. Nothing leaves your machine.

- **Semantic search**: text queries over photos with `jina-clip-v2` (1024-D embeddings).
- **Face search**: find a person with InsightFace `buffalo_l` (512-D identity vectors), including multi-person search and saved identity corrections.
- **Hybrid search**: `S = S_semantic + β·S_face`, with an adjustable β slider.
- **Scene Explorer**: on-demand Mask R-CNN segmentation, then search by a clicked subject.
- **Library tools**: tags, notes, folders, duplicate suppression, indexing telemetry, and offline browsing from cached thumbnails.
- **Clients**: FastAPI + vanilla JS web app, plus a PyQt6 desktop GUI.
- **Production portal** (optional): face-verified login with email recovery and TOTP for admins. See [docs/PRODUCTION_PORTAL.md](docs/PRODUCTION_PORTAL.md).

## Workflow

```
 folder of photos ─► index (thumbnails + CLIP + faces) ─► SQLite + vector cache
                                                            │
        text query ─┐                                       ▼
        face / upload ─┼─► semantic | face | hybrid search ─► ranked results ─► inspect, tag, note, slideshow
        clicked object ─┘            (Scene Explorer)
```

1. Enter a photo folder in **Indexing Engine** and start indexing (resumable, GPU-safe).
2. Browse the library, or pick a search mode: Semantic, Face (choose a detected face or upload one), or Hybrid.
3. Open a result in the Inspector to see its faces and scene objects, add tags and notes, or play a slideshow.

| Library | Semantic search | Inspector |
| :-: | :-: | :-: |
| ![Library](docs/screenshots/01_library_grid.png) | ![Search](docs/screenshots/03_semantic_search.png) | ![Inspector](docs/screenshots/02_photo_inspector.png) |

Demo images are public-domain samples (scikit-image).

## Quick start

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt -r requirements-web.txt
python tools/bootstrap_admin.py        # create the first admin (12+ char password)
MYMULME_PRODUCTION=0 ./run.sh web      # local mode -> http://127.0.0.1:8000/admin  (Windows: run_web.bat)
./run.sh gui        # desktop app             (Windows: run.bat)
python -m pytest tests/
```

Without `MYMULME_PRODUCTION=0` the app starts in locked-down production mode (admin + TOTP required). Use `requirements-linux.txt` on Linux; `transformers` and `huggingface-hub` are pinned because newer versions break the Jina model.

Full setup, GPU notes, and platform support: [docs/INSTALL.md](docs/INSTALL.md).

## Layout

```
mymulme/      application package (API, search, indexing, models, web_static/)
tests/        pytest suite
tools/        admin bootstrap, install verification, capture helpers
docs/         install guide, architecture, reports, changelog of work
wheels/       bundled insightface wheel
run.sh, run*.bat, install.*   launchers and installers
```

## Security

- Local-only by default: loopback binding, local CORS, cross-origin mutation blocks.
- Upload limits (20 MB / 50 MP), Pillow verification, randomized storage names.
- Photo library, databases, embeddings, model caches, logs and `.env*` files are git-ignored (only `.env.production.example`, with placeholders, is tracked).
- Production mode requires you to generate `MYMULME_IDENTITY_KEY` and `MYMULME_MEDIA_KEY` yourself; no secrets ship in this repo.
- Face data is biometric data. Get consent before indexing other people's photos.

## Credits

See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and [CHANGELOG.md](CHANGELOG.md).
