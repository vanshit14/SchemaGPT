"""Structural and schema checks. Execution also requires the restricted reader."""

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError
from sqlglot.optimizer.qualify import qualify


class CorrectableSQLError(ValueError):
    """A query error that can justify one fresh generation attempt."""


# SQLGlot node names for the subset we currently support.
ALLOWED_NODES = {
    "select", "from", "table", "tablealias", "identifier", "column", "star",
    "alias", "literal", "null", "boolean", "distinct", "join", "where",
    "group", "having", "order", "ordered", "limit", "offset", "paren",
    "subquery", "exists", "in", "between", "like", "is", "and", "or", "not",
    "eq", "neq", "gt", "gte", "lt", "lte", "add", "sub", "mul", "div", "neg",
    "count", "sum", "avg", "min", "max", "coalesce", "round",
}


def validate_sql(sql):
    """Return the parsed SELECT tree or raise ValueError for unsupported SQL."""
    if not isinstance(sql, str) or not sql.strip():
        raise ValueError("Expected a non-empty SQL string")

    try:
        tokens = sqlglot.tokenize(sql, read="mysql")
        if any(token.comments for token in tokens):
            raise ValueError("SQL comments are unsupported")
        statements = sqlglot.parse(sql, read="mysql")
    except SqlglotError as error:
        raise CorrectableSQLError("Could not parse the generated MySQL query") from error

    if len(statements) != 1 or not isinstance(statements[0], exp.Select):
        raise ValueError("Expected exactly one SELECT statement")

    tree = statements[0]
    if not tree.find(exp.Table):
        raise ValueError("Expected a query over a database table")

    # Inspect nested queries too. Unknown features require review before use.
    for node in tree.walk():
        if node.key not in ALLOWED_NODES:
            raise ValueError(f"Unsupported SQL construct: {node.key}")
        if isinstance(node, exp.Select) and not node.expressions:
            raise CorrectableSQLError("SELECT must specify what to return")
        if isinstance(node, exp.Table) and (node.db or node.catalog):
            raise ValueError("Use unqualified table names only")

    return tree


def validate_tables(tree, schema):
    """Check base table names against the complete schema snapshot."""
    if not isinstance(schema, dict) or not schema:
        raise ValueError("Expected a non-empty schema metadata object")

    for table in tree.find_all(exp.Table):
        # In FROM products AS p, the table name is products and the alias is p.
        if table.name not in schema:
            raise CorrectableSQLError(f"Unknown table in schema metadata: {table.name}")


def validate_columns(tree, schema):
    """Resolve column references after validate_tables has checked base tables."""
    # SQLGlot expects {table: {column: SQL type}} instead of a list of columns.
    columns = {}
    for table in tree.find_all(exp.Table):
        metadata = schema[table.name].get("columns")
        if not metadata:
            raise ValueError(f"Missing column metadata for {table.name}")
        columns[table.name] = {col["name"]: col["type"] for col in metadata}

    try:
        # Qualification rewrites the tree, so keep the original query intact.
        qualify(tree.copy(), dialect="mysql", schema=columns)
    except SqlglotError as error:
        raise CorrectableSQLError(f"Column validation failed: {error}") from error
