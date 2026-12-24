from app.query_service import ask_database
from app.timing import measure


def timed_ask(question, clarifications=()):
    timings = []
    try:
        with measure(timings, "Total request"):
            return ask_database(question, clarifications, timings=timings)
    finally:
        print("\n========== Timings ==========")
        for stage, seconds in timings:
            print(f"{stage:<20} {seconds:9.3f} s")


def display_results(result):
    print("\n========== Results ==========")
    if not result["rows"]:
        print("No matching rows.")
        return

    def cell(value):
        text = "NULL" if value is None else str(value)
        text = "".join(c if c.isprintable() else " " for c in text)
        return text if len(text) <= 40 else text[:37] + "..."

    lines = [[cell(value) for value in row] for row in [result["columns"], *result["rows"]]]
    widths = [max(map(len, column)) for column in zip(*lines)]
    for index, line in enumerate(lines):
        print(" | ".join(value.ljust(width) for value, width in zip(line, widths)))
        if index == 0:
            print("-+-".join("-" * width for width in widths))
    if result["truncated"]:
        print(f"Showing the first {len(result['rows'])} rows. More rows matched.")


def run_cli():
    print("\n========== SchemaGPT ==========")
    print("Use /cancel to start over or /exit to quit.")

    while True:
        question = input("\nAsk a database question: ").strip()
        if question.lower() == "/exit":
            return
        if not question or question.lower() == "/cancel":
            continue

        clarifications = []
        while True:
            try:
                results, response = timed_ask(question, clarifications)
            except Exception as error:
                print("\nSchemaGPT Error:", error)
                break

            print("\n========== Retrieved Tables ==========")
            for result in results:
                print(f"{result['table']} (score: {result['hybrid_score']:.5f})")

            if response.get("service_retried"):
                print("Retried Gemini once after a temporary service error (503).")
            if response.get("correction_attempted"):
                print("Gemini revised its response after a SQL error.")
            status = response["status"]
            title = "Insufficient Schema" if status == "insufficient_schema" else "Query Interpretation"
            print(f"\n========== {title} ==========")
            print(response["interpretation"])

            if status == "ready":
                print("\n========== Query Plan ==========")
                print(response["query_plan"])
                print("\n========== Generated SQL ==========")
                print(response["sql"])
                display_results(response["result"])
                break
            if status == "insufficient_schema":
                break

            prompt = response["clarification_question"]
            print("\n========== Clarification Required ==========")
            print(prompt)
            answer = input("Your answer: ").strip()
            while not answer:
                answer = input("Enter an answer or /cancel: ").strip()
            if answer.lower() == "/exit":
                return
            if answer.lower() == "/cancel":
                break
            clarifications.append((prompt, answer))


if __name__ == "__main__":
    try:
        run_cli()
    except (EOFError, KeyboardInterrupt):
        print()
