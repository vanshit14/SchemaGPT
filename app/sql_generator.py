
import os
import json
import urllib.request
import urllib.error

from dotenv import load_dotenv
from app.response_validator import validate_response

load_dotenv()

API_KEY = os.getenv("GEMINI_API_KEY")
MODEL = "gemini-3.8-flash"

API_URL = (
    f"https://generativelanguage.googleapis.com/v1beta/"
    f"models/{MODEL}:generateContent"
)


def generate_sql(question, schema_context):

    if not API_KEY:
        raise ValueError("GEMINI_API_KEY is missing from .env")

    prompt = f"""
You are a database query understanding and MySQL SQL generation system.

Analyze the user's question using the supplied database schema.

Return a JSON object with exactly these fields:

{{
    "status": "ready | clarification_required | insufficient_schema",
    "interpretation": "Your understanding of the user's request",
    "clarification_question": null,
    "query_plan": {{
        "operation": "filter | aggregation | join | ranking | other",
        "tables": [],
        "columns": [],
        "conditions": [],
        "group_by": [],
        "order_by": [],
        "limit": null
    }},
    "sql": null
}}

GENERAL INSTRUCTIONS:

1. Use only tables and columns present in the schema.
2. Follow the actual foreign-key relationships when joining tables.
3. Understand the meaning of the user's question before generating SQL.
4. Distinguish filtering individual records from filtering aggregated results.
5. Do not aggregate data unless the question requires aggregation.
6. Preserve the level of detail requested by the user.
7. Do not invent thresholds, dates, columns or business rules.
8. If the question has multiple materially different interpretations,
   return clarification_required and ask one concise question.
9. If the required data is absent from the schema,
   return insufficient_schema.
10. Generate only read-only SELECT SQL when status is ready.
11. Do not include Markdown code fences.
12. Return valid JSON only.

Always give a non-empty interpretation and choose exactly one status.

When status is ready:
- Provide the query_plan object with exactly the seven fields shown.
- Choose one primary operation from the listed options.
- Use arrays of non-empty strings for tables, columns, conditions, group_by
  and order_by. Include at least one table. Use [] for unused lists.
- Set limit to a positive integer or null.
- Provide the corresponding MySQL SELECT statement as a non-empty sql string.
- Set clarification_question to null.

When status is clarification_required:
- Explain the ambiguity in interpretation.
- Provide one clarification question.
- Set sql and query_plan to null.

When status is insufficient_schema:
- Explain what required information is missing.
- Set sql, query_plan and clarification_question to null.

DATABASE SCHEMA:

{schema_context}

USER QUESTION:

{question}
"""

    request_body = {
        "contents": [
            {
                "role": "user",
                "parts": [{"text": prompt}]
            }
        ],
        "generationConfig": {
            "temperature": 0.1,
            "responseMimeType": "application/json",
            "thinkingConfig": {
                "thinkingLevel": "LOW"
            }
        }
    }

    request = urllib.request.Request(
        API_URL,
        data=json.dumps(request_body).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": API_KEY
        },
        method="POST"
    )

    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            result = json.loads(response.read().decode("utf-8"))

        candidates = result.get("candidates", [])

        if not candidates:
            raise RuntimeError("Gemini returned no response candidates")

        candidate = candidates[0]
        reason = candidate.get("finishReason")
        if reason != "STOP":
            raise RuntimeError(f"Gemini generation did not finish normally ({reason})")

        parts = candidate.get("content", {}).get("parts", [])

        response_text = "".join(
            part.get("text", "") for part in parts
        ).strip()

        if not response_text:
            raise RuntimeError("Gemini returned an empty response")

        try:
            parsed_response = json.loads(response_text)
        except json.JSONDecodeError as error:
            raise ValueError("Gemini returned invalid JSON") from error

        validate_response(parsed_response)
        return parsed_response

    except urllib.error.HTTPError as error:
        error_details = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(
            f"Gemini API error ({error.code}): {error_details}"
        ) from error

    except urllib.error.URLError as error:
        raise RuntimeError(
            f"Could not connect to Gemini API: {error.reason}"
        ) from error
