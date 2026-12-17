"""Command-line interface for corpus preflight and import."""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from .core import DEFAULT_PRIORITIES, import_validated_corpus, validate_corpus


def _parse_translation(value: str) -> tuple[str, Path]:
    run_id, separator, path = value.partition("=")
    if not separator or not run_id or not path:
        raise argparse.ArgumentTypeError("Use RUN_ID=PATH for each --translation")
    return run_id, Path(path)


def _parse_priority(value: str) -> tuple[str, int]:
    run_id, separator, priority = value.partition("=")
    if not separator:
        raise argparse.ArgumentTypeError("Use RUN_ID=INTEGER for --priority")
    try:
        return run_id, int(priority)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Priority must be an integer") from exc


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Validate/import mAnki translation artifacts into TiDB")
    parser.add_argument("--source", type=Path, required=True, help="Immutable vocabulary.json")
    parser.add_argument(
        "--translation", action="append", type=_parse_translation, required=True,
        help="Translation artifact as RUN_ID=PATH; repeat for each run",
    )
    parser.add_argument("--priority", action="append", type=_parse_priority, default=[])
    parser.add_argument("--expected-rows", type=int, default=30731)
    parser.add_argument("--batch-size", type=int, default=500)
    parser.add_argument("--dry-run", action="store_true", help="Validate artifacts without DB access")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    priorities = dict(DEFAULT_PRIORITIES)
    priorities.update(dict(args.priority))
    corpus = validate_corpus(
        args.source, args.translation, priorities, expected_rows=args.expected_rows
    )
    print("Preflight: PASS")
    print(f"Source rows: {len(corpus.source_rows)}")
    print(f"Translation artifacts: {len(corpus.translations)}")
    print(f"Unique translated source rows: {len(corpus.canonical)}")
    print(f"Conflicting source rows: {len(corpus.conflict_ids)}")
    print(f"Artifact translation rows: {sum(len(a.rows) for a in corpus.translations)}")
    if args.dry_run:
        print("Dry run: no database connection or writes performed")
        return 0

    required = ("TIDB_HOST", "TIDB_PORT", "TIDB_USER", "TIDB_PASSWORD", "TIDB_DATABASE")
    missing = [name for name in required if not os.environ.get(name)]
    if missing:
        raise SystemExit(f"Missing environment variables: {', '.join(missing)}")

    import mysql.connector

    connection = mysql.connector.connect(
        host=os.environ["TIDB_HOST"],
        port=int(os.environ["TIDB_PORT"]),
        user=os.environ["TIDB_USER"],
        password=os.environ["TIDB_PASSWORD"],
        database=os.environ["TIDB_DATABASE"],
        ssl_ca=os.environ.get("TIDB_SSL_CA", "/etc/ssl/certs/ca-certificates.crt"),
        ssl_verify_cert=True,
        ssl_verify_identity=True,
        connection_timeout=20,
    )
    try:
        totals = import_validated_corpus(connection, corpus, args.batch_size)
        print(f"Import: PASS {totals}")
    finally:
        connection.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
