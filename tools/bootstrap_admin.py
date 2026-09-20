#!/usr/bin/env python3
"""Create the first production administrator from terminal-provided credentials."""
from __future__ import annotations

import getpass
import base64
import secrets
import urllib.parse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from mymulme.config import DB_PATH
from mymulme.db import DB


def main() -> int:
    db = DB(DB_PATH)
    username = input("Administrator username: ").strip()
    full_name = input("Administrator name: ").strip() or "Administrator"
    password = getpass.getpass("Administrator password (12+ characters): ")
    confirm = getpass.getpass("Confirm password: ")
    if len(password) < 12 or password != confirm or password in {"admin123", "password123"}:
        print("Password must match, contain at least 12 characters, and not be a known default.", file=sys.stderr)
        return 2
    user = db.create_user(username, password, role="admin", full_name=full_name)
    if user is None:
        print("That username already exists.", file=sys.stderr)
        return 1
    secret = base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")
    db.set_admin_totp(int(user["id"]), secret)
    label = urllib.parse.quote(f"MyMulMe:{username}")
    uri = f"otpauth://totp/{label}?secret={secret}&issuer=MyMulMe&digits=6&period=30"
    print(f"Administrator {username!r} created. Add this secret to your authenticator app:")
    print(secret)
    print(uri)
    print("Then open /admin to sign in.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
