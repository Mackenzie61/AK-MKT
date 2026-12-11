"""Helpers for running PostgreSQL's command line tools (pg_dump, pg_restore) with our DATABASE_URL."""

import glob
import os
import shutil
import sys
from pathlib import Path
from urllib.parse import unquote, urlparse

import db


def find_tool(name):
    """Find a PostgreSQL command line tool, even when its folder is not on the PATH (common on Windows)."""
    found = shutil.which(name)
    if found:
        return found
    exe = name + (".exe" if os.name == "nt" else "")
    patterns = [r"C:\Program Files\PostgreSQL\*\bin", "/usr/lib/postgresql/*/bin",
                "/opt/homebrew/opt/postgresql*/bin", "/Applications/Postgres.app/Contents/Versions/*/bin"]
    for pattern in patterns:
        for folder in sorted(glob.glob(pattern), reverse=True):
            candidate = Path(folder) / exe
            if candidate.exists():
                return str(candidate)
    sys.exit(f"Could not find {name}. Add PostgreSQL's 'bin' folder (for example "
             r"C:\Program Files\PostgreSQL\16\bin) to your PATH and try again.")


def connection():
    """Return (command line arguments, environment, database name) for DATABASE_URL.

    The password goes in the PGPASSWORD environment variable, not on the command line,
    so it does not show up in process lists.
    """
    parts = urlparse(db.DATABASE_URL)
    env = dict(os.environ)
    if parts.password:
        env["PGPASSWORD"] = unquote(parts.password)
    args = ["-h", parts.hostname or "localhost", "-p", str(parts.port or 5432),
            "-U", unquote(parts.username or "postgres")]
    return args, env, parts.path.lstrip("/")
