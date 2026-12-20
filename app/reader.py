"""Dedicated MySQL connection for read-only queries. No discovery credentials."""
import os
from contextlib import contextmanager

import pymysql
from dotenv import load_dotenv

from app.schema_graph import load_schema


def check_grants(grants, database, tables):
    """Accept only the direct table grants used by this local setup."""
    account = "`schemagpt_reader`@`localhost`"
    expected = {f"GRANT USAGE ON *.* TO {account}"}
    for table in tables:
        expected.add(f"GRANT SELECT ON `{database}`.`{table}` TO {account}")
    if not tables or set(grants) != expected:
        raise PermissionError("Reader grants differ from the expected table-only SELECT grants")


@contextmanager
def reader_connection():
    load_dotenv()
    password = os.getenv("DB_READER_PASSWORD")
    database = os.getenv("DB_NAME")
    if not password or not database:
        raise ValueError("Set DB_READER_PASSWORD and DB_NAME before using the reader")

    connection = pymysql.connect(
        host=os.getenv("DB_HOST", "localhost"),
        port=int(os.getenv("DB_PORT", "3306")),
        user="schemagpt_reader",
        password=password,
        database=database,
        connect_timeout=5,
        read_timeout=10,
        write_timeout=5,
        autocommit=True,
    )
    try:
        with connection.cursor() as cursor:
            cursor.execute("SHOW GRANTS")
            check_grants([row[0] for row in cursor.fetchall()], database, load_schema())
            cursor.execute("SET SESSION max_execution_time = 5000")
            cursor.execute("START TRANSACTION READ ONLY")
        yield connection
    finally:
        connection.close()


if __name__ == "__main__":
    with reader_connection() as connection, connection.cursor() as cursor:
        cursor.execute("SELECT CURRENT_USER(), DATABASE(), @@session.max_execution_time")
        user, database, timeout = cursor.fetchone()
        print(f"Reader verified: {user} on {database}, SELECT timeout {timeout} ms")
