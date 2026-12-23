"""Command line entry point. JSON goes to stdout; everything for people goes to stderr."""

import argparse
import datetime
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit

from openai import OpenAI

from . import document, llm, report
from .checks import run_checks
from .confidence import Assessment, assess
from .document import Document, DocumentError
from .llm import LLMError
from .models import FIELDS, RawExtraction

DEFAULT_BASE_URL = "https://api.anthropic.com/v1/"
DEFAULT_MODELS = {"api.anthropic.com": "claude-opus-5-6", "api.openai.com": "gpt-6.3-astra"}

EXIT_FAILED = 1
EXIT_BAD_INPUT = 2


class SetupError(Exception):
    """The environment is not configured. The message is shown to the user as is."""


def main() -> int:
    parser = argparse.ArgumentParser(description="Turn a construction change order into JSON.")
    parser.add_argument("file", nargs="?", help='a PDF or text file, or "-" for pasted text')
    parser.add_argument("--schema", action="store_true", help="print the output schema and exit")
    arguments = parser.parse_args()
    if arguments.schema:
        print(report.schema_json())
        return 0
    if not arguments.file:
        _say("Which file? Use: make extract FILE=<path>")
        return EXIT_BAD_INPUT

    path = Path(arguments.file)
    try:
        client, model = connect()
        source = document.load_text(sys.stdin.buffer.read()) if str(path) == "-" else (
            document.load(path)
        )  # fmt: skip
        raw, source, assessment = process(client, model, source)
    except (DocumentError, SetupError) as error:
        _say(f"Error: {error}")
        return EXIT_BAD_INPUT
    except LLMError as error:
        _say(f"Error: {error}")
        return EXIT_FAILED

    print(report.to_json(report.build_output(raw, assessment)))
    _say(report.review_note(report.display_name(path), raw, source, assessment))
    return 0


def connect() -> tuple[OpenAI, str]:
    key = os.environ.get("LLM_API_KEY")
    if not key:
        raise SetupError("LLM_API_KEY is not set. See .env.example.")
    base_url = os.environ.get("LLM_BASE_URL") or DEFAULT_BASE_URL
    host = urlsplit(base_url).hostname or base_url
    model = os.environ.get("LLM_MODEL") or DEFAULT_MODELS.get(host)
    if not model:
        raise SetupError(f"Set LLM_MODEL to a model that {host} offers.")
    return OpenAI(api_key=key, base_url=base_url, timeout=llm.TIMEOUT_SECONDS), model


def process(
    client: OpenAI, model: str, source: Document
) -> tuple[RawExtraction, Document, Assessment]:
    """The whole pipeline: read, verify, check, score."""
    raw, seen = llm.extract(client, model, source, warn=_say)
    cited = [getattr(raw, name).page for name in FIELDS]
    verified = document.add_ocr(seen, (page for page in cited if page))
    for warning in verified.warnings:
        _say(f"Warning: {warning}")
    issues = run_checks(raw, verified, today=datetime.date.today())
    return raw, verified, assess(raw, verified, issues)


def _say(message: str) -> None:
    print(message, file=sys.stderr)
