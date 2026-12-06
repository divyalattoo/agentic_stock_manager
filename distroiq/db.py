import argparse
import sqlite3
from pathlib import Path
from distroiq import config

SCHEMA_FILE = Path(__file__).with_name("schema.sql")

def connect(db_path: Path = config.DB_PATH) ->sqlite3.Connection:
    """Open the database with DistroIQ's standard settings."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON")
    # rows come back usable by column name: row["sku_id"], not row[0]
    conn.row_factory = sqlite3.Row
    return conn

def create_schema(reset: bool = False) -> list[str]:
    """Create all tables, indexes and views. Returns the table names created."""
    if reset and config.DB_PATH.exists():
        config.DB_PATH.unlink()

    conn = connect()
    try:
        conn.executescript(SCHEMA_FILE.read_text())
        conn.commit()
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"
        ).fetchall()
        return [row["name"] for row in rows]
    finally:
        conn.close()

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Create the DistroIQ database.")
    parser.add_argument("--reset", action ="store_true", help="deleteand recreate")
    args = parser.parse_args()

    tables = create_schema(reset=args.reset)
    print(f"database = {config.DB_PATH}")
    print(f"tables   = {', '.join(tables)}")