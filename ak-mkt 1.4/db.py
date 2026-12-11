"""Database connection helper for AK MKT.

Every other file asks this one for a connection. The connection string comes
from the DATABASE_URL setting, which can live in a local `.env` file (not
committed to GitHub) or in an environment variable.
"""

import os
from contextlib import contextmanager

import psycopg2
from psycopg2.extras import RealDictCursor

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:  # python-dotenv is optional; real environment variables still work
    pass

DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/akmkt"
)


@contextmanager
def get_conn():
    """Open a connection for one unit of work.

    Commits if the block finishes normally, rolls back if it raises, and always
    closes the connection. Everything inside one `with get_conn()` block is a
    single transaction.
    """
    conn = psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
