"""Local JSON reports for live SQL benchmarks. No database rows or credentials."""
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from statistics import median
from uuid import uuid4


REPORT_DIR = Path(__file__).resolve().parents[1] / "reports"


def summary(results):
    sql = [r for r in results if r["expected"] == "ready"]
    times = [r["seconds"] for r in sql if r["actual"] == "ready"]
    outcomes = Counter(r["outcome"] for r in results)
    return {
        "completed": len(results),
        "sql_cases": len(sql),
        "executed": len(times),
        "matches": outcomes["match"],
        "comparable": sum(outcomes[key] for key in (
            "match", "row mismatch", "column count mismatch", "order mismatch"
        )),
        "median_executed_seconds": median(times) if times else None,
        "expected_statuses": dict(Counter(r["expected"] for r in results)),
        "outcomes": dict(outcomes),
        "corrections": sum(bool(r["correction_attempted"]) for r in results),
    }


def new_report(benchmark, model, numbers):
    now = datetime.now(timezone.utc)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    path = REPORT_DIR / f"{now:%Y%m%dT%H%M%SZ}_{numbers[0]}-{numbers[-1]}_{uuid4().hex}.json"
    report = {"benchmark": benchmark, "model": model, "created_utc": now.isoformat(),
              "case_numbers": numbers, "results": []}
    save(path, report)
    print("Report:", path)
    return path, report


def save(path, report):
    report["summary"] = summary(report["results"])
    # Replace only after writing a complete JSON document.
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    temp.replace(path)


def combine(paths):
    reports = [json.loads(path.read_text(encoding="utf-8")) for path in paths]
    first = reports[0]
    by_number = {}
    for report in reports:
        for key in ("benchmark", "model"):
            if report[key] != first[key]:
                raise ValueError(f"Cannot combine different {key} values")
        for row in report["results"]:
            number = row["case_number"]
            if number in by_number:
                raise ValueError(f"Repeated case {number}. Choose one attempt per case.")
            by_number[number] = row
    if not by_number:
        raise ValueError("No completed cases to combine")
    numbers = sorted(by_number)
    path, merged = new_report(first["benchmark"], first["model"], numbers)
    merged["results"] = [by_number[n] for n in numbers]
    merged["sources"] = [path.name for path in paths]
    save(path, merged)
    return merged["summary"]
