"""One-time local reader setup. Running this changes MySQL grants and .env."""
import os
import re
import secrets
from pathlib import Path

from dotenv import dotenv_values

from app.db import get_connection
from app.schema_graph import load_schema


def main():
    env = Path(__file__).resolve().parents[1] / ".env"
    if os.getenv("DB_HOST", "localhost") not in ("localhost", "127.0.0.1"):
        raise ValueError("This setup is for local MySQL only")
    if not env.is_file() or env.is_symlink() or "DB_READER_PASSWORD" in dotenv_values(env) or os.getenv("DB_READER_PASSWORD"):
        raise ValueError("Expected a local .env without existing reader credentials")

    database = os.environ["DB_NAME"]
    tables = sorted(load_schema())
    if not tables or not all(re.fullmatch(r"[A-Za-z0-9_]+", name) for name in [database, *tables]):
        raise ValueError("Expected simple database and table names")

    with get_connection() as connection, connection.cursor() as cursor:
        cursor.execute(
            "SELECT TABLE_NAME FROM information_schema.TABLES "
            "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_TYPE = 'BASE TABLE'"
        )
        if {row["TABLE_NAME"] for row in cursor.fetchall()} != set(tables):
            raise ValueError("Refresh schema metadata before creating the reader")

        password = secrets.token_urlsafe(32) + "aA7!"
        # CREATE without IF NOT EXISTS prevents modifying an existing account.
        cursor.execute("CREATE USER 'schemagpt_reader'@'localhost' IDENTIFIED BY %s", (password,))
        try:
            for table in tables:
                cursor.execute(
                    f"GRANT SELECT ON `{database}`.`{table}` TO 'schemagpt_reader'@'localhost'"
                )
            with env.open("a", encoding="utf-8") as file:
                file.write(f"\nDB_READER_PASSWORD={password}\n")
        except Exception:
            # MySQL account statements commit immediately. Undo only this new account.
            cursor.execute("DROP USER 'schemagpt_reader'@'localhost'")
            raise
    print(f"Created local reader for {len(tables)} tables. Run python -m app.reader to verify.")


if __name__ == "__main__":
    main()
