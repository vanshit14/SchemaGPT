"""Public JSON contracts for questions and clarification follow-ups."""
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


class RequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class AskRequest(RequestModel):
    question: str = Field(
        min_length=1,
        max_length=2000,
        examples=["Show the three cheapest products with their names and prices."],
    )


class Clarification(RequestModel):
    clarification_question: str = Field(min_length=1, max_length=2000)
    answer: str = Field(min_length=1, max_length=2000)


class ClarifyRequest(AskRequest):
    model_config = ConfigDict(json_schema_extra={
        "examples": [{
            "question": "Show inventory records with low stock.",
            "clarifications": [{
                "clarification_question": "What quantity counts as low?",
                "answer": "Fewer than 10 units per warehouse.",
            }],
        }]
    })

    clarifications: list[Clarification] = Field(
        min_length=1,
        max_length=5,
        description="All clarification questions and answers, oldest first.",
    )


class QueryPlan(BaseModel):
    operation: str
    tables: list[str]
    columns: list[str]
    conditions: list[str]
    group_by: list[str]
    order_by: list[str]
    limit: int | None


class QueryResult(BaseModel):
    columns: list[str]
    # Keep positional rows so duplicate column names cannot overwrite each other.
    rows: list[list[str | int | float | Decimal | datetime | date | None]]
    truncated: bool


class Answer(BaseModel):
    interpretation: str
    retrieved_tables: list[str]
    service_retried: bool = False
    correction_attempted: bool = False


class Ready(Answer):
    status: Literal["ready"]
    query_plan: QueryPlan
    sql: str
    result: QueryResult
    clarification_question: None = None


class NoQuery(Answer):
    query_plan: None = None
    sql: None = None
    result: None = None


class ClarificationRequired(NoQuery):
    status: Literal["clarification_required"]
    clarification_question: str


class InsufficientSchema(NoQuery):
    status: Literal["insufficient_schema"]
    clarification_question: None = None


AskResponse = Annotated[
    Ready | ClarificationRequired | InsufficientSchema, Field(discriminator="status")
]
