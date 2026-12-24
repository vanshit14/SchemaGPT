"""Validate and run one bounded MySQL SELECT using the restricted reader."""
import pymysql
from sqlglot import exp
from sqlglot.errors import ErrorLevel

from app.reader import reader_connection
from app.schema_graph import load_schema
from app.timing import measure
from app.sql_validator import CorrectableSQLError, validate_sql, validate_tables, validate_columns

MAX_ROWS = 100
# Only forward fixed feedback for errors raised by the generated statement.
QUERY_FEEDBACK = {
    1052: "Ambiguous column. Qualify column names with the correct table aliases.",
    1055: "Invalid grouping. Check non-aggregated columns against GROUP BY.",
    1064: "MySQL rejected the query syntax. Use MySQL 8 syntax.",
}


def prepare_sql(sql):
    tree = validate_sql(sql)
    schema = load_schema()
    validate_tables(tree, schema)
    validate_columns(tree, schema)

    # Bound the outer query on the server. One extra row signals truncation.
    limit = tree.args.get("limit")
    if limit is not None and not (
        isinstance(limit.expression, exp.Literal) and limit.expression.is_int
    ):
        raise ValueError("Expected a non-negative integer LIMIT")
    if limit is None or int(limit.expression.this) > MAX_ROWS:
        tree = tree.limit(MAX_ROWS + 1)
    return tree.sql(dialect="mysql", identify=True, unsupported_level=ErrorLevel.RAISE)


def execute_sql(sql, *, timings=None):
    with measure(timings, "SQL validation"):
        statement = prepare_sql(sql)
    try:
        with (
            measure(timings, "MySQL access"),
            reader_connection() as connection,
            connection.cursor() as cursor,
        ):
            try:
                cursor.execute(statement)
            except pymysql.MySQLError as error:
                feedback = QUERY_FEEDBACK.get(error.args[0]) if error.args else None
                if feedback:
                    raise CorrectableSQLError(feedback) from error
                raise
            columns = [column[0] for column in cursor.description]
            rows = cursor.fetchmany(MAX_ROWS + 1)
    except pymysql.MySQLError as error:
        code = error.args[0] if error.args else None
        if code == 3024:
            raise RuntimeError("Query exceeded the MySQL execution timeout.") from error
        if code in (1044, 1045, 1142):
            raise RuntimeError("MySQL denied reader access. Check reader grants and credentials.") from error
        if code in (2002, 2003, 2006, 2013):
            raise RuntimeError("Reader connection failed or was lost.") from error
        raise RuntimeError(f"MySQL query failed (code {code}).") from error

    return {
        "columns": columns,
        "rows": rows[:MAX_ROWS],
        "truncated": len(rows) > MAX_ROWS,
        "statement": statement,
    }
