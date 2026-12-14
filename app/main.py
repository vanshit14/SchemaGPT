
from app.retrieval import retrieve_relevant_schema
from app.sql_generator import generate_sql


def ask_database(question):

    # Retrieve relevant database schema
    retrieved_results = retrieve_relevant_schema(question)

    if not retrieved_results:
        raise RuntimeError("No relevant schema was retrieved.")

    # Prepare schema context for Gemini
    schema_context = "\n\n".join(
        result["document"]
        for result in retrieved_results
    )

    # Understand question and generate SQL
    response = generate_sql(
        question=question,
        schema_context=schema_context
    )

    return retrieved_results, response


if __name__ == "__main__":

    print("\n========== SchemaGPT ==========")

    question = input("\nAsk a database question: ").strip()

    if not question:
        print("Please enter a question.")

    else:
        try:
            retrieved_results, response = ask_database(question)

            print("\n========== Retrieved Tables ==========")

            for result in retrieved_results:
                print(
                    f"{result['table']} "
                    f"(score: {result['hybrid_score']:.5f})"
                )

            print("\n========== Query Interpretation ==========")
            print(response["interpretation"])

            status = response["status"]

            if status == "ready":
                print("\n========== Query Plan ==========")
                print(response["query_plan"])

                print("\n========== Generated SQL ==========")
                print(response["sql"])

            elif status == "clarification_required":
                print("\n========== Clarification Required ==========")
                print(response["clarification_question"])

            else:
                print("\n========== Insufficient Schema ==========")
                print(response["interpretation"])

        except Exception as error:
            print("\nSchemaGPT Error:", error)
