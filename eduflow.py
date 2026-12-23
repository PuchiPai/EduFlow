import argparse
from contextlib import ExitStack
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import statistics
import sys
from time import perf_counter_ns

import psycopg
from psycopg.rows import dict_row

from back4app.client import ParseClient
from back4app.setup import sync_back4app


ROOT = Path(__file__).resolve().parent
OPERATIONS = {
    "overdue": ("course_id", "threshold", "as_of"),
    "progress": ("course_id", "student_id"),
    "queue": ("course_id",),
    "history": ("assignment_id", "student_id"),
}
SQL = {
    name: (ROOT / "sql" / f"{name}.sql").read_text(encoding="utf-8")
    for name in OPERATIONS
}


def utc_text(value):
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    raise TypeError(f"Cannot serialize {type(value).__name__}")


def print_json(value):
    print(json.dumps(value, default=utc_text, ensure_ascii=False, indent=2))


def connect_postgres():
    dsn = os.environ.get("DATABASE_URL")
    local_settings = {} if dsn else {"passfile": str(ROOT / ".local" / "pgpass.conf")}
    return psycopg.connect(
        dsn or "postgresql://eduflow@127.0.0.1:55432/eduflow",
        options="-c search_path=eduflow -c timezone=UTC",
        autocommit=True,
        row_factory=dict_row,
        **local_settings,
    )


def connect_back4app():
    names = ("BACK4APP_APP_ID", "BACK4APP_MASTER_KEY")
    missing = [name for name in names if not os.environ.get(name)]
    if missing:
        raise RuntimeError(f"Set environment variables {', '.join(missing)}")
    return ParseClient(*(os.environ[name] for name in names))


def init_postgres(connection):
    with connection.transaction():
        for filename in ("schema.sql", "migrations/001_integrity.sql", "seed.sql"):
            connection.execute((ROOT / "sql" / filename).read_text(encoding="utf-8"))
    connection.execute("ANALYZE")


def postgres_query(connection, operation, params):
    rows = connection.execute(SQL[operation], params).fetchall()
    return [
        {key: utc_text(value) if isinstance(value, datetime) else value for key, value in row.items()}
        for row in rows
    ]


def compare(results, operation):
    if len(results) == 2:
        first, second = results.values()
        if first != second:
            raise RuntimeError(f"Different results for {operation}: {json.dumps(results, ensure_ascii=False)}")


def benchmark(backends, params, runs, warmup):
    measurements = []
    summary = []
    for operation, keys in OPERATIONS.items():
        inputs = {key: params[key] for key in keys}
        samples = {backend: [] for backend in backends}
        baseline = None
        order = list(backends)
        for trial in range(warmup + runs):
            results = {}
            for backend in order if trial % 2 == 0 else reversed(order):
                start = perf_counter_ns()
                rows = backends[backend](operation, inputs)
                milliseconds = (perf_counter_ns() - start) / 1_000_000
                results[backend] = rows
                if trial >= warmup:
                    samples[backend].append(milliseconds)
                    measurements.append({
                        "operation": operation, "backend": backend,
                        "trial": trial - warmup + 1, "ms": round(milliseconds, 6), "rows": len(rows),
                    })
            compare(results, operation)
            rows = next(iter(results.values()))
            if baseline is not None and rows != baseline:
                raise RuntimeError(f"Result changed during the benchmark: {operation}")
            baseline = rows
        for backend, times in samples.items():
            summary.append({
                "operation": operation, "backend": backend, "rows": len(baseline),
                "median_ms": round(statistics.median(times), 3),
                "p95_ms": round(sorted(times)[math.ceil(len(times) * 0.95) - 1], 3),
            })
    return {
        "parameters": params, "runs": runs, "warmup": warmup,
        "results_compared": len(backends) == 2, "summary": summary, "measurements": measurements,
    }


def bounded_integer(minimum, maximum):
    def parse(value):
        integer = int(value)
        if not minimum <= integer <= maximum:
            raise argparse.ArgumentTypeError(f"Expected an integer between {minimum} and {maximum}")
        return integer
    return parse


def timestamp(value):
    try:
        instant = datetime.fromisoformat(value)
        if instant.utcoffset() is not None and instant.microsecond % 1000 == 0:
            return utc_text(instant)
    except (ValueError, OverflowError):
        pass
    raise argparse.ArgumentTypeError("Use an ISO timestamp with an offset and millisecond precision")


def main():
    parser = argparse.ArgumentParser(description="EduFlow PostgreSQL and Back4app comparison")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init-postgres", help="Create and seed the eduflow schema")
    commands.add_parser("sync-back4app", help="Create private classes and import PostgreSQL demo rows")
    commands.add_parser("verify-back4app", help="Compare schemas, rows and pointers without writing")
    query = commands.add_parser("query", help="Run a business query")
    query.add_argument("operation", choices=OPERATIONS)
    bench = commands.add_parser("benchmark", help="Measure the four operations")
    bench.add_argument("--runs", type=bounded_integer(1, 200), default=30)
    bench.add_argument("--warmup", type=bounded_integer(0, 20), default=3)
    bench.add_argument("--output", type=Path)
    for command in (query, bench):
        command.add_argument("--backend", choices=("postgres", "back4app", "both"), default="postgres")
        for entity in ("course", "student", "assignment"):
            command.add_argument(f"--{entity}-id", type=bounded_integer(1, 2**31 - 1), default=1)
        command.add_argument("--threshold", type=bounded_integer(0, 2**31 - 1), default=2)
        command.add_argument("--as-of", type=timestamp, default="2026-03-01T00:00:00.000Z")
    args = parser.parse_args()

    with ExitStack() as stack:
        if args.command == "init-postgres":
            init_postgres(stack.enter_context(connect_postgres()))
            print("PostgreSQL schema and demo data initialized.")
            return
        if args.command in ("sync-back4app", "verify-back4app"):
            print_json(sync_back4app(
                stack.enter_context(connect_postgres()), connect_back4app(),
                verify_only=args.command == "verify-back4app",
            ))
            return

        params = {name: getattr(args, name) for name in ("course_id", "student_id", "assignment_id", "threshold", "as_of")}
        backends = {}
        if args.backend in ("postgres", "both"):
            connection = stack.enter_context(connect_postgres())
            backends["postgres"] = lambda operation, inputs: postgres_query(connection, operation, inputs)
        if args.backend in ("back4app", "both"):
            backends["back4app"] = connect_back4app().call
        if args.command == "query":
            inputs = {name: params[name] for name in OPERATIONS[args.operation]}
            results = {name: run(args.operation, inputs) for name, run in backends.items()}
            compare(results, args.operation)
            print_json(results)
        else:
            result = benchmark(backends, params, args.runs, args.warmup)
            if args.output:
                args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
            print_json({key: value for key, value in result.items() if key != "measurements"})


if __name__ == "__main__":
    try:
        main()
    except (psycopg.Error, RuntimeError, OSError) as error:
        print(f"EduFlow: {error}", file=sys.stderr)
        sys.exit(1)
