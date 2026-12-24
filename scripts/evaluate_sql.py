"""Check reference SQL locally. Add --live to evaluate SchemaGPT via Gemini."""
import argparse
import hashlib
import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter
from urllib.error import HTTPError

from app.sql_executor import execute_sql
from scripts.evaluation_reports import combine, new_report, save, summary


@dataclass(frozen=True)
class Case:
    question: str
    sql: str | None = None
    ordered: bool = False
    status: str = "ready"


DEFAULT_CASES = Path(__file__).resolve().parents[1] / "benchmarks" / "ecommerce.json"


def load_cases(path):
    records = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(records, list) or not records:
        raise ValueError("Expected a nonempty JSON array of benchmark cases")
    cases = []
    seen = set()
    for index, record in enumerate(records, 1):
        try:
            case = Case(**record)
        except TypeError as error:
            raise ValueError(f"Invalid fields in case {index}") from error
        if not isinstance(case.question, str) or not case.question.strip():
            raise ValueError(f"Missing question in case {index}")
        key = case.question.strip().casefold()
        if key in seen:
            raise ValueError(f"Duplicate question in case {index}")
        seen.add(key)
        if type(case.ordered) is not bool:
            raise ValueError(f"Invalid ordered flag in case {index}")
        if case.status == "ready":
            if not isinstance(case.sql, str) or not case.sql.strip():
                raise ValueError(f"Missing reference SQL in case {index}")
        elif case.status not in ("clarification_required", "insufficient_schema") or case.sql is not None or case.ordered:
            raise ValueError(f"Invalid non-query case {index}")
        cases.append(case)
    return cases


def compare(expected, actual, ordered):
    if expected["truncated"] or actual["truncated"]:
        return "truncated"
    if len(expected["columns"]) != len(actual["columns"]):
        return "column count mismatch"
    left, right = expected["rows"], actual["rows"]
    # Counter preserves repeated rows while ignoring incidental row ordering.
    if Counter(left) != Counter(right):
        return "row mismatch"
    if ordered and list(left) != list(right):
        return "order mismatch"
    return "match" if left else "empty results, review manually"


def evaluate(ask, cases, references, *, offset=0, report=None):
    results = []
    pairs = zip(cases, references, strict=True)
    for number, (case, expected) in enumerate(pairs, start=offset + 1):
        print(f"\n[{number}] {case.question}")
        start = perf_counter()
        response = {}
        error_type = http_status = None
        try:
            _, response = ask(case.question)
        except (ValueError, RuntimeError, OSError) as error:
            elapsed = perf_counter() - start
            outcome = "timeout" if isinstance(error, TimeoutError) else "error"
            error_type = type(error).__name__
            if isinstance(error.__cause__, HTTPError):
                http_status = error.__cause__.code
            print("  Failure:", error_type, f"HTTP {http_status}" if http_status else "")
        else:
            elapsed = perf_counter() - start
            outcome = response["status"]
            if case.status != "ready":
                if outcome == case.status:
                    outcome = "correct " + case.status
                else:
                    outcome = f"expected {case.status}, got {outcome}"
            elif outcome == "ready":
                outcome = compare(expected, response["result"], case.ordered)
                if outcome != "match":
                    print("  Generated:", response["sql"])
                    print("  Reference:", case.sql)
        print(" ", outcome)
        results.append({
            "case_number": number, "question": case.question, "expected": case.status,
            "actual": response.get("status"), "outcome": outcome,
            "seconds": round(elapsed, 6),
            "error_type": error_type, "http_status": http_status,
            "correction_attempted": response.get("correction_attempted", False) if response else None,
            "service_retried": response.get("service_retried", False) if response else None,
        })
        if report is not None:
            path, data = report
            data["results"] = results
            save(path, data)
    stats = summary(results)
    print_summary(stats)
    return stats


def print_summary(stats):
    outcomes = Counter(stats["outcomes"])
    for status in ("clarification_required", "insufficient_schema"):
        total = stats["expected_statuses"].get(status, 0)
        if total:
            print(f"Correct {status}: {outcomes['correct ' + status]}/{total}")
    count = stats["sql_cases"]
    if count:
        print("SQL cases only")
        print(f"Confirmed matches: {stats['matches']}/{count}")
        print(f"Queries executed: {stats['executed']}/{count}")
        if stats["executed"]:
            print(f"Median request time for executed queries: {stats['median_executed_seconds']:.3f} s")
        if stats["comparable"]:
            print(f"Matches among comparable results: {stats['matches']}/{stats['comparable']}")
        else:
            print("No comparable results. SQL correctness could not be measured.")
    print("Outcomes:", stats["outcomes"])
    print("Returned responses after correction:", stats["corrections"])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true", help="Send benchmark questions to Gemini")
    mode.add_argument("--combine", nargs="+", type=Path, help="Merge distinct completed cases offline")
    parser.add_argument("--offset", type=int, default=0, help="Number of questions to skip")
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES, help="JSON file for the active schema")
    parser.add_argument("--limit", type=int, default=5, help="Maximum questions to run (default 5)")
    args = parser.parse_args(argv)
    if args.combine:
        try:
            print_summary(combine(args.combine))
        except (ValueError, KeyError, OSError) as error:
            parser.error(str(error))
        return
    if args.limit < 1:
        parser.error("--limit must be positive")
    all_cases = load_cases(args.cases)
    if not 0 <= args.offset < len(all_cases):
        parser.error(f"--offset must be between 0 and {len(all_cases) - 1}")
    cases = all_cases[args.offset:args.offset + args.limit]
    print(f"{args.cases.name}: {len(cases)} cases", dict(Counter(c.status for c in cases)))
    references = []
    numbers = list(range(args.offset + 1, args.offset + len(cases) + 1))
    for number, case in zip(numbers, cases):
        print(f"[{number}]", end=" ")
        if case.status != "ready":
            references.append(None)
            print(f"Expected {case.status} | {case.question}")
            continue
        result = execute_sql(case.sql)
        if result["truncated"]:
            raise ValueError(f"Reference exceeds row cap: {case.question}")
        references.append(result)
        print(f"Reference: {len(result['rows'])} rows | {case.question}")
    if args.live:
        from app.main import timed_ask
        from app.sql_generator import MODEL
        print("Gemini model:", MODEL)
        benchmark = {"file": args.cases.name, "sha256": hashlib.sha256(args.cases.read_bytes()).hexdigest()}
        report = new_report(benchmark, MODEL, numbers)
        evaluate(timed_ask, cases, references, offset=args.offset, report=report)
    else:
        print("Reference checks only. Use --live to measure generated answers.")


if __name__ == "__main__":
    main()
