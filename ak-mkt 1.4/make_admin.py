"""Give an existing account administrator access.

    python make_admin.py someone@example.com

The person must register on the website first. Administrator access is never
something a visitor can ask for through the site, so it is set here instead.
"""

import sys

from db import get_conn


def main():
    if len(sys.argv) != 2:
        print("Usage: python make_admin.py EMAIL")
        sys.exit(1)
    email = sys.argv[1].strip().lower()
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("UPDATE users SET is_admin = TRUE WHERE email = %s RETURNING name", (email,))
        row = cur.fetchone()
    if row:
        print(f"{row['name']} ({email}) is now an administrator. Log out and back in to see the Manage Inventory link.")
    else:
        print(f"No account found for {email}. Register on the website first.")


if __name__ == "__main__":
    main()
