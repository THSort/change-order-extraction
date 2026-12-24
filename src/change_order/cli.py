"""Command line entry point. JSON goes to stdout; everything for people goes to stderr."""

import argparse
import sys
from pathlib import Path

from . import report
from .document import Document, DocumentError, load_file, load_text
from .llm import LLMError, SetupError, create_client
from .pipeline import run_pipeline

STDIN_ARGUMENT = "-"

EXIT_FAILED = 1
EXIT_BAD_INPUT = 2


def main() -> int:
    arguments = _parse_arguments()
    if arguments.schema:
        print(report.schema_json())
        return 0
    if not arguments.file:
        _print_to_stderr("Which file? Use: make extract FILE=<path>")
        return EXIT_BAD_INPUT
    try:
        _extract_and_print(arguments.file)
    except (DocumentError, SetupError) as error:
        _print_to_stderr(f"Error: {error}")
        return EXIT_BAD_INPUT
    except LLMError as error:
        _print_to_stderr(f"Error: {error}")
        return EXIT_FAILED
    return 0


def _parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Turn a construction change order into JSON.")
    parser.add_argument("file", nargs="?", help='a PDF or text file, or "-" for pasted text')
    parser.add_argument("--schema", action="store_true", help="print the output schema and exit")
    return parser.parse_args()


def _extract_and_print(file_argument: str) -> None:
    client, model = create_client()
    document = _load_input(file_argument)
    extraction, checked_document, assessment = run_pipeline(
        client, model, document, warn=_print_to_stderr
    )
    print(report.to_json(report.build_output(extraction, assessment)))
    name = "pasted text" if file_argument == STDIN_ARGUMENT else Path(file_argument).name
    _print_to_stderr(report.review_note(name, extraction, checked_document, assessment))


def _load_input(file_argument: str) -> Document:
    if file_argument == STDIN_ARGUMENT:
        return load_text(sys.stdin.buffer.read())
    return load_file(Path(file_argument))


def _print_to_stderr(message: str) -> None:
    print(message, file=sys.stderr)
