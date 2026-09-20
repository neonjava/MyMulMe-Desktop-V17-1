# MyMulMe production pilot

## What is implemented

- Public landing page at `/` and `/portal`.
- Name and email registration, email verification, explicit biometric consent, and administrator approval.
- Simple three-pose camera verification: forward, turn right, and turn left.
- Server-side face continuity, identity consistency, image-change, and face-quality checks across all three views.
- Encrypted InsightFace templates; capture frames and WebM evidence are temporary and deleted after processing.
- Face-only participant login with a fixed minimum score and best-versus-second-best margin.
- Photo-only private gallery with opaque, expiring media URLs and no identifiers or metadata.
- Administrator approval and security-audit console at `/admin/identities`.
- Existing full photo/search/indexing console at `/admin`.
- Argon2id administrator passwords, TOTP, hashed sessions, security headers, rate limits, and production protection of the legacy API.
- Email-assisted, administrator-reviewed face re-enrollment.

## First start

```bash
cd /home/neonjava/MyMulMe-analysis/MyMulMe_Desktop_V17_1
.venv/bin/pip install -r requirements-web.txt
.venv/bin/python tools/bootstrap_admin.py
```

The bootstrap command prints a TOTP secret and `otpauth://` address. Add it to an authenticator application before closing the terminal. The historical `admin/admin123` account is removed automatically.

Copy `.env.production.example` to a file outside the Git repository, fill in the two generated keys and SMTP settings, export those variables, then start the origin on loopback:

```bash
MYMULME_PRODUCTION=1 .venv/bin/python run_web.py --host 127.0.0.1 --port 8000
```

Camera and microphone access requires HTTPS outside localhost. Create a named Cloudflare Tunnel and point its public hostname at `http://127.0.0.1:8000`. Set the same HTTPS hostname in `MYMULME_PUBLIC_URL`.

## Pilot workflow

1. Participant opens the public URL and registers.
2. They verify their email and complete the camera challenge.
3. Administrator opens `/admin/identities`, signs in with password and TOTP, and approves the registration.
4. Approval builds the participant gallery from the existing indexed faces.
5. Participant selects **Sign in with face** and completes a new randomized challenge.

## Security and accuracy limits

This is a self-hosted pilot presentation-attack detector. It checks one-face visibility, head-pose image changes, and consistent InsightFace identity across forward, right, and left views. It is stronger than still-photo matching, but it is not a certified defense against sophisticated real-time deepfake or virtual-camera injection.

Before inviting real participants:

- Test printed photographs, phone displays, prerecorded video, virtual cameras, unchanged poses, multiple faces, darkness, glasses, and head coverings.
- Label a representative set of genuine and impostor attempts and calibrate the login threshold and margin.
- Review each initial gallery for false matches.
- Configure SMTP; local verification tokens are returned only to loopback clients when SMTP is absent.
- Back up `data/mymulme.db` and the identity encryption key separately. Losing the key makes templates unrecoverable; losing both together exposes them.
- Keep port 8000 bound to loopback and expose only the Cloudflare hostname.

## Cloud migration seam

The photo catalog remains SQLite for the ten-user pilot. Identity tables, media token generation, and photo delivery are isolated behind the production portal module so they can later move to PostgreSQL, Redis, and S3-compatible storage without changing participant screens. That migration is required before scaling beyond a small single-machine pilot.
