"""Shared query workflow for the CLI and HTTP endpoints."""
from app.sql_generator import GeminiBudget, generate_sql
from app.sql_executor import execute_sql
from app.sql_validator import CorrectableSQLError
from app.timing import measure


def ask_database(question, clarifications=(), *, timings=None):
    """Return retrieved schema and the validated answer for one user submission."""
    # Only user-provided text influences table ranking.
    search_text = " ".join([question] + [answer for _, answer in clarifications])
    with measure(timings, "Schema retrieval"):
        # Import once on first use so loading the service doesn't start PyTorch.
        from app.retrieval import retrieve_relevant_schema
        retrieved_results = retrieve_relevant_schema(search_text)

    if not retrieved_results:
        raise RuntimeError("No relevant schema was retrieved.")

    # Prepare schema context for Gemini
    schema_context = "\n\n".join(
        result["document"]
        for result in retrieved_results
    )

    # Gemini needs both sides of the exchange to interpret short answers.
    for prompt, answer in clarifications:
        question += f"\nClarification asked: {prompt}\nUser answer: {answer}"

    budget = GeminiBudget()
    correction = None
    for attempt in range(2):
        with measure(timings, "Gemini correction" if attempt else "Gemini generation"):
            response = generate_sql(
                question=question, schema_context=schema_context, correction=correction, budget=budget
            )
        if response["status"] != "ready":
            break

        try:
            result = execute_sql(response["sql"], timings=timings)
        except CorrectableSQLError as error:
            if attempt == 1:
                raise
            correction = {"previous_sql": response["sql"], "reason": str(error)}
            continue

        response = {**response, "result": result}
        break

    if budget.retried:
        response = {**response, "service_retried": True}
    if correction:
        response = {**response, "correction_attempted": True}
    return retrieved_results, response
