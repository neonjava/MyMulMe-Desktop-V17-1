# Data and Index Report

Generated: 2026-09-18

## Database health

| Metric | Value |
|---|---:|
| SQLite integrity check | `ok` |
| Database size | approximately 983.5 MB |
| Backup present | Yes, `data/mymulme.db.backup` |
| Backup size | approximately 983.5 MB |
| Data directory total | approximately 1.9 GB |
| Thumbnail cache | approximately 526 MB |

## Index completeness

| Entity | Count | Completion |
|---|---:|---:|
| Photos | 24,027 | 100% registered |
| Semantic indexed photos | 24,027 | 100% |
| Semantic vectors | 24,027 × 1,024-D | 100% |
| Face-indexed photos | 24,027 | 100% |
| Face embeddings | 209,159 × 512-D | — |
| Face-indexed photos with no detected face | 1,528 | 6.36% of photos |
| Photos containing at least one detected face | 22,499 | 93.64% of photos |

Face-indexed means face detection was attempted and stored as complete. A photo can validly be face-indexed with zero detected faces.

## Source folders

| Folder | Photos | Semantic | Face indexed |
|---|---:|---:|---:|
| `/run/media/neonjava/neonjava/MyMulMe` | 15,347 | 15,347 | 15,347 |
| `/run/media/neonjava/neonjava/MyMulMe/ComLot 10-06-26` | 8,674 | 8,674 | 8,674 |
| `/home/neonjava/MyMulMe-analysis/test-photos` | 6 | 6 | 6 |

The database reports three distinct folder strings. The second external folder is a child of the first root.

## Human metadata

| Item | Count |
|---|---:|
| Tags defined | 8 |
| Photo-tag links | 105 |
| Photos with notes | 1 |

Tag usage: `tag-a` 100 photos; `astronaut`, `tag-b`, `gpu-demo`, `red`, and `sample-test` one photo each; `bulk-test` and `demo` currently zero photos.

## Face-density sample distribution

| Faces in a photo | Photo count |
|---:|---:|
| 0 | 1,528 |
| 1 | 3,216 |
| 2 | 2,248 |
| 3 | 2,116 |
| 4 | 1,900 |
| 5 | 1,694 |
| 6 | 1,495 |
| 7 | 1,228 |
| 8 | 1,138 |
| 9 | 940 |
| 10 | 766 |

The full distribution continues beyond 20 faces per photo, consistent with event and group photographs.

## Database contents

The `photos` records include path, filename, folder, dimensions, notes, filesystem timestamps/sizes, semantic blob/dimension, index flags, and file-state snapshots for invalidation. The `faces` table links face number, bounding box, embedding blob/dimension, and detection score to a photo. Tags use normalized tag and photo-tag link tables.

## Backup and recovery observations

- The backup is a complete physical database-sized artifact, but its freshness should be checked before relying on it after metadata edits.
- SQLite uses WAL/SHM side files while running. Copying only the main database during active writes is not a reliable backup procedure; use SQLite backup APIs or stop the application first.
- Originals are not inside the database. Recovery of the library requires both the database and the external photo storage.
- Thumbnails allow degraded browsing when originals are unavailable, but they do not replace original-resolution backups.

