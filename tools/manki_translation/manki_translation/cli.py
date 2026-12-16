"""CLI for context-aware vocabulary translation."""
from __future__ import annotations

import argparse
import json
import os
from typing import Any
from pathlib import Path

from dotenv import load_dotenv

from .translator import OpenAITranslator, translate_vocabulary
from .worker import worker_bounds


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="manki-translation")
    commands = parser.add_subparsers(dest="command", required=True)
    translate = commands.add_parser(
        "translate",
        help="Translate existing vocabulary JSON using a selected backend",
    )
    translate.add_argument("--input-json", type=Path, required=True)
    translate.add_argument("--output-json", type=Path)
    translate.add_argument("--backend", choices=("openai", "local"), default=None)
    translate.add_argument("--model")
    translate.add_argument("--base-url")
    translate.add_argument("--limit", type=int, default=0)
    translate.add_argument("--start-index", type=int, default=0)
    translate.add_argument("--worker-index", type=int)
    translate.add_argument("--retry-failed", action="store_true")
    translate.add_argument("--checkpoint-interval", type=int, default=100)
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    if args.limit < 0:
        parser.error("--limit must be >= 0")
    if args.start_index < 0:
        parser.error("--start-index must be >= 0")
    if args.worker_index is not None:
        if args.limit:
            parser.error("--worker-index cannot be combined with --limit")
        try:
            source_data = json.loads(args.input_json.read_text(encoding="utf-8"))
            start, end = worker_bounds(len(source_data["entries"]), args.worker_index, 2)
        except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
            parser.error(f"Invalid worker input: {exc}")
        args.start_index = start
        args.limit = end - start
    if args.checkpoint_interval < 1:
        parser.error("--checkpoint-interval must be >= 1")
    if not args.input_json.is_file():
        parser.error(f"Input JSON does not exist: {args.input_json}")

    load_dotenv()
    output_path = args.output_json or args.input_json.with_name("vocabulary_translated.json")
    backend = args.backend or os.getenv("AI_BACKEND", "openai")

    translator: Any
    if backend == "local":
        from .local_translator import LocalQwenTranslator

        translator = LocalQwenTranslator(model=args.model)
    else:
        translator = OpenAITranslator(
            model=args.model or os.getenv("AI_MODEL"),
            base_url=args.base_url or os.getenv("AI_BASE_URL"),
        )

    report = translate_vocabulary(
        args.input_json,
        output_path,
        translator,
        limit=args.limit,
        start_index=args.start_index,
        retry_failed=args.retry_failed,
        checkpoint_interval=args.checkpoint_interval,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
