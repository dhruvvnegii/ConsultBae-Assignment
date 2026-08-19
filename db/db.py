"""
Tiny shared helper so both the Task 1 ingest script and the Task 3 web app
talk to the SAME SQLite database file, using the SAME schema.

Kept deliberately boring: one function to get a connection, one to make sure
the tables exist. No ORM - plain sqlite3 so every line is easy to explain.
"""

import os
import sqlite3

# The database file lives at the project root so every script can find it
# with the same relative path regardless of which folder it's run from.
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(BASE_DIR, "consultbae.db")
SCHEMA_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "schema.sql")


def get_connection():
    """Return a sqlite3 connection with row access by column name."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    """Create all tables if they don't already exist. Safe to call every run."""
    with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
        schema_sql = f.read()
    conn = get_connection()
    conn.executescript(schema_sql)
    conn.commit()
    conn.close()


if __name__ == "__main__":
    init_db()
    print(f"Database ready at: {DB_PATH}")
