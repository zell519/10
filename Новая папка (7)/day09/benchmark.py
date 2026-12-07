#!/usr/bin/env python3
"""Compare two SQLite queries before and after adding their supporting indexes."""

import argparse
import csv
import json
import sqlite3
import statistics
import time
from pathlib import Path
from typing import Dict, List, Sequence, Tuple


MEASUREMENTS = 5
QUERY_PARAMETERS = {
    "customer_status": (42_424, "paid"),
    "date_region": ("2024-06-01T00:00:00", "2024-06-08T00:00:00"),
}
INDEXES = (
    "CREATE INDEX idx_sales_customer_status ON sales(customer_id, status)",
    "CREATE INDEX idx_sales_created_at ON sales(created_at)",
)
OUTPUT_FIELDS = ("query", "phase", "measurement", "elapsed_ms", "result_json")


def read_queries(queries_path: Path) -> Dict[str, str]:
    queries: Dict[str, str] = {}
    current_name = None
    current_lines: List[str] = []
    for line in queries_path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped.startswith("-- QUERY:"):
            if current_name is not None:
                queries[current_name] = "\n".join(current_lines).strip()
            current_name = stripped.split(":", 1)[1].strip()
            current_lines = []
        elif current_name is not None and not stripped.startswith("--"):
            current_lines.append(line)
    if current_name is not None:
        queries[current_name] = "\n".join(current_lines).strip()

    if set(queries) != set(QUERY_PARAMETERS):
        raise ValueError(f"Expected SQL queries {sorted(QUERY_PARAMETERS)}, found {sorted(queries)}")
    return queries


def explain(connection: sqlite3.Connection, query: str, parameters: Sequence[object]) -> List[str]:
    return [
        str(row[3])
        for row in connection.execute("EXPLAIN QUERY PLAN " + query, parameters).fetchall()
    ]


def run_query(
    connection: sqlite3.Connection, query: str, parameters: Sequence[object]
) -> Tuple[float, List[Tuple[object, ...]]]:
    started = time.perf_counter()
    rows = connection.execute(query, parameters).fetchall()
    elapsed_ms = (time.perf_counter() - started) * 1_000
    return elapsed_ms, rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    base_dir = Path(__file__).resolve().parent
    parser.add_argument("--database", type=Path, default=base_dir / "data" / "sales.db")
    parser.add_argument("--queries", type=Path, default=base_dir / "queries.sql")
    parser.add_argument("--output-dir", type=Path, default=base_dir)
    args = parser.parse_args()
    if not args.database.is_file():
        parser.error(f"Database not found: {args.database}. Run load_data.py first.")

    queries = read_queries(args.queries)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    result_path = args.output_dir / "benchmark_results.csv"
    plans_path = args.output_dir / "explain_plans.txt"
    report_path = args.output_dir / "benchmark_output.txt"
    report: List[str] = []
    all_results: Dict[Tuple[str, str], List[float]] = {}
    expected_rows: Dict[str, List[Tuple[object, ...]]] = {}
    plans: Dict[Tuple[str, str], List[str]] = {}

    with sqlite3.connect(args.database) as connection:
        connection.execute("DROP INDEX IF EXISTS idx_sales_customer_status")
        connection.execute("DROP INDEX IF EXISTS idx_sales_created_at")
        connection.commit()

        for phase in ("before_index", "after_index"):
            if phase == "after_index":
                for statement in INDEXES:
                    connection.execute(statement)
                connection.commit()

            for query_name, query in queries.items():
                parameters = QUERY_PARAMETERS[query_name]
                plans[(phase, query_name)] = explain(connection, query, parameters)
                run_query(connection, query, parameters)  # Warm-up; not included in the measurements.
                timings: List[float] = []
                phase_rows = None
                for _ in range(MEASUREMENTS):
                    elapsed_ms, rows = run_query(connection, query, parameters)
                    if phase_rows is None:
                        phase_rows = rows
                    elif rows != phase_rows:
                        raise RuntimeError(f"Unstable query result for {query_name} during {phase}")
                    timings.append(elapsed_ms)

                if phase == "before_index":
                    expected_rows[query_name] = phase_rows or []
                elif phase_rows != expected_rows[query_name]:
                    raise RuntimeError(f"Index changed query results for {query_name}")
                all_results[(phase, query_name)] = timings

    with result_path.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=OUTPUT_FIELDS)
        writer.writeheader()
        for (phase, query_name), timings in all_results.items():
            rows = expected_rows[query_name]
            result_json = json.dumps(rows, ensure_ascii=False, separators=(",", ":"))
            for measurement, elapsed_ms in enumerate(timings, start=1):
                writer.writerow(
                    {
                        "query": query_name,
                        "phase": phase,
                        "measurement": measurement,
                        "elapsed_ms": f"{elapsed_ms:.6f}",
                        "result_json": result_json,
                    }
                )

    report.append(f"SQLite version: {sqlite3.sqlite_version}")
    report.append(f"Measurements per query and phase: {MEASUREMENTS} (after one warm-up)")
    report.append("Results are fetched fully and checked for equality before/after indexing.")
    report.append("")
    for query_name in queries:
        before = all_results[("before_index", query_name)]
        after = all_results[("after_index", query_name)]
        before_median = statistics.median(before)
        after_median = statistics.median(after)
        improvement = before_median / after_median if after_median else float("inf")
        report.append(
            f"{query_name}: median before={before_median:.6f} ms; "
            f"after={after_median:.6f} ms; speedup={improvement:.2f}x"
        )
    report.append("")
    report.append(f"CSV results: {result_path}")
    report.append(f"EXPLAIN plans: {plans_path}")

    with plans_path.open("w", encoding="utf-8", newline="\n") as plans_file:
        for phase in ("before_index", "after_index"):
            plans_file.write(f"=== {phase} ===\n")
            for query_name in queries:
                plans_file.write(f"{query_name}:\n")
                for plan_line in plans[(phase, query_name)]:
                    plans_file.write(f"  {plan_line}\n")
                plans_file.write("\n")

    report_text = "\n".join(report) + "\n"
    report_path.write_text(report_text, encoding="utf-8")
    print(report_text, end="")
    print(plans_path.read_text(encoding="utf-8"), end="")


if __name__ == "__main__":
    main()
