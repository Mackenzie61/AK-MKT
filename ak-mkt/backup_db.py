"""Back up the whole AK MKT database (users, items, purchases) to one file.

    python backup_db.py

Creates backups/akmkt_YYYYMMDD_HHMMSS.dump. Keep copies somewhere other than this computer.
Restore with restore_db.py. The backups folder is ignored by git because it contains user data.
"""

import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pgtools


def main():
    args, env, dbname = pgtools.connection()
    folder = Path(__file__).parent / "backups"
    folder.mkdir(exist_ok=True)
    outfile = folder / f"{dbname}_{datetime.now():%Y%m%d_%H%M%S}.dump"

    result = subprocess.run([pgtools.find_tool("pg_dump"), *args, "-Fc", "-f", str(outfile), dbname],
                            env=env, capture_output=True, text=True)
    if result.returncode != 0:
        outfile.unlink(missing_ok=True)
        sys.exit(f"Backup failed:\n{result.stderr.strip()}")
    print(f"Backup saved: {outfile} ({outfile.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
