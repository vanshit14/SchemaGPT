"""HTTP entry point for SchemaGPT."""
import logging
from pathlib import Path
from urllib.error import HTTPError, URLError

from pymysql import MySQLError

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api_models import AskRequest, AskResponse, ClarifyRequest
from app.query_service import ask_database

app = FastAPI(title="SchemaGPT")
STATIC_DIR = Path(__file__).with_name("static")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", include_in_schema=False)
async def workspace():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health")
async def health() -> dict[str, str]:
    """Check API liveness without querying external services."""
    return {"status": "ok"}


@app.post("/ask", response_model=AskResponse)
def ask(request: AskRequest):
    """Answer one question, ask for clarification, or explain missing schema."""
    return _run_query(request.question)


@app.post("/clarify", response_model=AskResponse)
def clarify(request: ClarifyRequest):
    """Send the original question and all answered clarifications, oldest first.

    If the response asks another question, append its clarification_question
    and your answer to the list. The server does not store conversation history.
    """
    exchanges = [(item.clarification_question, item.answer) for item in request.clarifications]
    return _run_query(request.question, exchanges)


def _run_query(question: str, clarifications=()):
    # The shared service uses blocking HTTP and MySQL calls.
    timings = []
    try:
        tables, answer = ask_database(question, clarifications, timings=timings)
    except TimeoutError as error:
        # measure() records the failed stage in its finally block.
        detail = "The query service timed out."
        if timings:
            stage, seconds = timings[-1]
            detail = f"{stage} timed out after {seconds:.1f} s."
        if isinstance(error.__cause__, HTTPError) and error.__cause__.code == 503:
            detail += " Gemini returned HTTP 503 with too little time left to retry."
        logging.getLogger("uvicorn.error").warning("Query timeout. %s Stages: %s", detail, timings)
        raise HTTPException(504, detail) from error
    except ValueError as error:
        raise HTTPException(502, "Could not produce a validated answer.") from error
    except (RuntimeError, OSError) as error:
        detail = _service_failure(error)
        logging.getLogger("uvicorn.error").warning("Query failed. %s", detail)
        raise HTTPException(503, detail) from error

    return {**answer, "retrieved_tables": [item["table"] for item in tables]}


def _service_failure(error):
    # Only report known causes. Raw exceptions may contain private details.
    cause = error.__cause__
    if isinstance(cause, HTTPError):
        if cause.code == 503:
            return "Gemini is temporarily unavailable (HTTP 503). Try again in a minute."
        if cause.code == 429:
            return "Gemini rate limit or quota reached (HTTP 429). Check your API quota."
        return f"Gemini rejected the request (HTTP {cause.code})."
    if isinstance(cause, URLError):
        return "Could not connect to Gemini. Check the server's network connection."
    if isinstance(cause, MySQLError):
        return "MySQL could not complete the read-only query."
    return "The query service is unavailable."
