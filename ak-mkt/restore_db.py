"""Restore the AK MKT database from a backup made by backup_db.py.

    python restore_db.py backups/akmkt_20261207_093000.dump

This REPLACES the current contents of the database with the backup. Pass --yes to skip the question.
"""

import subprocess
import sys
from pathlib import Path

import pgtools


def main():
    files = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(files) != 1:
        sys.exit("Usage: python restore_db.py BACKUP_FILE [--yes]")
    backup = Path(files[0])
    if not backup.exists():
        sys.exit(f"Backup file not found: {backup}")

    args, env, dbname = pgtools.connection()
    if "--yes" not in sys.argv:
        answer = input(f"This will REPLACE everything in the '{dbname}' database with {backup.name}. Continue? [y/N] ")
        if answer.strip().lower() != "y":
            sys.exit("Cancelled. Nothing was changed.")

    result = subprocess.run([pgtools.find_tool("pg_restore"), *args, "--clean", "--if-exists", "--no-owner",
                             "-d", dbname, str(backup)], env=env, capture_output=True, text=True)
    if result.returncode != 0:
        sys.exit(f"Restore reported problems:\n{result.stderr.strip()}")
    print(f"Restored '{dbname}' from {backup}.")


if __name__ == "__main__":
    main()
