# Change order extraction

Reads a messy construction change order (PDF or pasted text) and prints validated JSON: nine fields, each with a confidence score, plus `needs_review`.

The model reads the document and quotes its evidence. Ordinary code then checks that evidence and decides how far to trust it. See [WRITEUP.md](WRITEUP.md) for the approach, the results and the known failure modes.

## Quick start

You need Python 3.11+, Poppler and Tesseract.

```bash
brew install poppler tesseract                  # macOS
sudo apt install poppler-utils tesseract-ocr    # Debian or Ubuntu

export LLM_API_KEY=...
export LLM_BASE_URL=https://api.anthropic.com/v1/   # any OpenAI-compatible endpoint
make extract FILE=examples/deductive-change.txt
```

The first run creates `.venv`. JSON goes to stdout. A review note for people goes to stderr, so `2>/dev/null` leaves only the JSON. For pasted text, use a text file or pipe it in: `pbpaste | make extract FILE=-`.

| Variable | Needed | Meaning |
|---|---|---|
| `LLM_API_KEY` | yes | Key for the endpoint |
| `LLM_BASE_URL` | no | Defaults to Anthropic's OpenAI-compatible endpoint |
| `LLM_MODEL` | for other endpoints | Defaults to `claude-opus-5-6` on Anthropic and `gpt-6.3-astra` on OpenAI. Only the Claude models have been tested. |

Use a model that can read images. If the endpoint rejects images, the tool reads the text alone, says so, and sends PDFs to review, because signatures cannot be seen.

## Reading the output

```json
"amount": {"value": -17180.23, "confidence": 0.6}
```

- **`null`** means the document does not state it. A confident `null` means "probably not there".
- **`confidence`** ranks what to check first. It is not a probability.

  | Score | Meaning |
  |---|---|
  | 0.95 | The quoted words were found by both readings of the page (its own text and OCR), or in pasted text |
  | 0.90 | Not in the document |
  | 0.85 | Found by one of the two readings |
  | 0.75 | Supported, but needs some interpretation |
  | 0.60 | Unconfirmed, or part of a check that failed |
  | 0.30 | The evidence is missing or contradicts it |

- **`needs_review`** is true if any check fails or any score is below 0.70. The review note gives every reason, with a page number.
- `schedule_impact_days` is the number as printed. Working days are not converted.

The full contract is in [`schema/change_order.schema.json`](schema/change_order.schema.json).

## Commands

| Command | What it does |
|---|---|
| `make extract FILE=<path>` | Extract one document |
| `make samples` | Extract every PDF in `samples/` into `outputs/` |
| `make test` | Run the tests, with no key or network |
| `make check` | Format, lint, type-check and test |
| `make eval` | Score the pipeline on labelled and damaged documents (needs a key, about 38 model calls) |
| `make schema` | Regenerate the JSON Schema |

The sample PDFs are not in the repo, because they contain names, emails and phone numbers. Put them in `samples/` to rerun them.

## How it fits together

```
file -> document.py -> llm.py -> document.py -> checks.py -> confidence.py -> report.py
        text, images   values    OCR of the     rules        scores,          JSON and
                       + quotes  quoted pages                needs_review     review note
```

| File | Job |
|---|---|
| `cli.py` | Order of the steps, settings and exit codes |
| `document.py` | Reads files. The only module that runs Poppler and Tesseract |
| `prompt.md` | The instructions to the model |
| `llm.py` | The request and its fallbacks. The only module that uses the network |
| `models.py` | What the model returns and what the tool prints |
| `evidence.py` | Finds quotes on the page |
| `checks.py` | The validation rules |
| `confidence.py` | The scores and the review decision |
| `report.py` | JSON and the review note |

## Privacy

Document text and page images are sent to the endpoint you configure. Anthropic keeps API data for up to 30 days with the default model.
