"""JSON Schema for the three answers accepted by the local response validator."""

from app.response_validator import OPERATIONS, PLAN_LISTS


def _object(properties):
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


_TEXT = {"type": "string"}
_NULL = {"type": "null"}
_PLAN = _object({
    "operation": {"type": "string", "enum": list(OPERATIONS)},
    **{name: {"type": "array", "items": _TEXT} for name in PLAN_LISTS},
    "limit": {"type": ["integer", "null"], "minimum": 1},
})
_PLAN["properties"]["tables"]["minItems"] = 1


def _answer(status, question, plan, sql):
    return _object({
        "status": {"type": "string", "enum": [status]},
        "interpretation": _TEXT,
        "clarification_question": question,
        "query_plan": plan,
        "sql": sql,
    })


RESPONSE_SCHEMA = {
    "anyOf": [
        _answer("ready", _NULL, _PLAN, _TEXT),
        _answer("clarification_required", _TEXT, _NULL, _NULL),
        _answer("insufficient_schema", _NULL, _NULL, _NULL),
    ]
}
