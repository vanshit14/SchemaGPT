"""Validate the structure of Gemini's answer before the CLI uses it."""

RESPONSE_FIELDS = {
    "status", "interpretation", "clarification_question", "query_plan", "sql"
}
PLAN_LISTS = ("tables", "columns", "conditions", "group_by", "order_by")
OPERATIONS = ("filter", "aggregation", "join", "ranking", "other")


def _require_fields(value, fields, name):
    if not isinstance(value, dict):
        raise ValueError(f"{name} must be a JSON object")
    missing = fields - value.keys()
    extra = value.keys() - fields
    if missing:
        raise ValueError(f"{name} is missing fields: {sorted(missing)}")
    if extra:
        raise ValueError(f"{name} has unexpected fields: {sorted(extra)}")


def _require_text(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")


def _validate_plan(plan):
    _require_fields(plan, {"operation", "limit", *PLAN_LISTS}, "query_plan")
    if plan["operation"] not in OPERATIONS:
        raise ValueError(f"query_plan.operation must be one of {OPERATIONS}")

    for field in PLAN_LISTS:
        items = plan[field]
        if not isinstance(items, list):
            raise ValueError(f"query_plan.{field} must be a list")
        for index, item in enumerate(items):
            _require_text(item, f"query_plan.{field}[{index}]")

    if not plan["tables"]:
        raise ValueError("query_plan.tables must contain at least one table")

    limit = plan["limit"]
    # Python treats booleans as integers, but true is not a valid row count.
    if limit is not None and (type(limit) is not int or limit < 1):
        raise ValueError("query_plan.limit must be a positive integer or null")


def validate_response(response):
    """Raise ValueError on a contract violation. SQL safety is checked separately."""
    _require_fields(response, RESPONSE_FIELDS, "response")
    _require_text(response["interpretation"], "interpretation")
    status = response["status"]
    question = response["clarification_question"]

    if status == "ready":
        _require_text(response["sql"], "sql")
        _validate_plan(response["query_plan"])
        if question is not None:
            raise ValueError("clarification_question must be null when ready")
    elif status in ("clarification_required", "insufficient_schema"):
        if response["sql"] is not None or response["query_plan"] is not None:
            raise ValueError(f"sql and query_plan must be null for {status}")
        if status == "clarification_required":
            _require_text(question, "clarification_question")
        elif question is not None:
            raise ValueError("clarification_question must be null for insufficient_schema")
    else:
        raise ValueError("Invalid response status")
