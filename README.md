# Change order extraction

Reads a messy construction change order (PDF or pasted text) and prints validated JSON: nine fields, each with a confidence score, plus `needs_review`.

The model reads the document and quotes its evidence. Ordinary code then checks that evidence and decides how far to trust it. See [WRITEUP.md](WRITEUP.md) for the approach, the results and the known failure modes.

[![Watch the one-minute demo](demo/preview.jpg)](demo/demo.mp4)

*Click for a one-minute demo: two live runs, then how it works. No sound.*

## Setup

You need Python 3.11 or later, Poppler, Tesseract, and a key for an OpenAI-compatible API.

**1. Install the system tools**

On macOS:

```bash
brew install python poppler tesseract
```

On Debian or Ubuntu:

```bash
sudo apt install python3-venv poppler-utils tesseract-ocr
```

Check that `python3 --version` shows 3.11 or later.

**2. Install the project and test it.** This needs no key.

```bash
make setup
make check
```

**3. Add your key.** Git ignores `.env`.

```bash
cp .env.example .env            # then fill in LLM_API_KEY
set -a; source .env; set +a     # repeat in each new terminal
```

**4. Extract a change order**

```bash
make extract FILE=examples/deductive-change.txt
```

JSON goes to stdout. A review note for people goes to stderr, so `2>/dev/null` leaves only the JSON. For pasted text, use a text file or pipe it in: `pbpaste | make extract FILE=-`.

### Settings

| Variable | Needed | Meaning |
|---|---|---|
| `LLM_API_KEY` | yes | Key for the endpoint |
| `LLM_BASE_URL` | no | Defaults to Anthropic's OpenAI-compatible endpoint |
| `LLM_MODEL` | for other endpoints | Defaults to `claude-opus-5-6` on Anthropic and `gpt-6.3-astra` on OpenAI. Only the Claude models have been tested. |

Use a model that can read images. If the endpoint rejects images, the tool reads the text alone, says so, and sends PDFs to review, because signatures cannot be seen.

### If something goes wrong

| Message | What to do |
|---|---|
| `LLM_API_KEY is not set` | Repeat step 3 in this terminal |
| `Set LLM_MODEL to a model that ... offers` | Your endpoint has no default model here, so name one |
| `... is not installed` | Repeat step 1 |
| `make setup` fails on an old Python | Install 3.11 or later, delete `.venv` and repeat step 2 |
| `OCR check skipped on page ...` | The result is still valid, but that page had one reading instead of two, so its scores are lower |

In Claude Code, you can also ask it to set up or debug the project. It follows [`set-up-and-debug`](.claude/skills/set-up-and-debug/SKILL.md).

The exit code is 0 for a result, 1 if the model could not be used, and 2 for bad input or settings. `make` reports any failure as 2.

## Reading the output

```json
"amount": {"value": -17180.23, "confidence": 0.6}
```

- **`null`** means the document does not state it. A confident `null` means "probably not there".
- **`confidence`** ranks what to check first. It is not a probability.

  | Score | Meaning |
  |---|---|
  | 0.95 | The quoted words were found by both readings of the page (its own text and OCR), or in a text file |
  | 0.90 | Not in the document |
  | 0.85 | Found by one of the two readings. A scan has only OCR, so this is the highest score for a value on it |
  | 0.75 | Supported, but needs some interpretation |
  | 0.60 | Unconfirmed, or part of a check that failed |
  | 0.30 | The evidence is missing or contradicts it |

- **`needs_review`** is true if any check fails or any score is below 0.70. The review note gives every reason, with its page where there is one.
- `schedule_impact_days` is the number as printed. Working days are not converted. A fraction of a day comes back as `null` and goes to review.
- Non-ASCII characters are escaped, so `é` is printed as `\u00e9`. Any JSON parser restores them.
- **Long files:** only the first 20 pages are sent as images, and text stops at 200,000 characters. A file over either limit always goes to review.

The full contract is in [`schema/change_order.schema.json`](schema/change_order.schema.json).

## Commands

| Command | What it does |
|---|---|
| `make setup` | Install into `.venv` (the other commands also do this on first use) |
| `make extract FILE=<path>` | Extract one document |
| `make samples` | Extract every PDF in `samples/` into `outputs/` |
| `make test` | Run the tests, with no key or network |
| `make check` | Format, lint, type-check and test |
| `make eval` | Score the pipeline on labelled and damaged documents (needs a key, about 38 model calls) |
| `make schema` | Regenerate the JSON Schema |

The sample PDFs are not in the repo, because they contain names, emails and phone numbers. Put them in `samples/` to rerun them.

**Names of real people from the samples are in this repo.** They appear in the outputs, the review notes, the evaluation labels and one scorecard. Consider that before you make the repo public.

## Project layout

| Path | Contents |
|---|---|
| `src/change_order/` | The pipeline |
| `tests/` | The tests, which replay fake model replies |
| `eval/` | Accuracy scoring: expected answers, invented PDFs and one scorecard per model |
| `schema/` | The published JSON Schema |
| `outputs/` | Results for the six samples, with their review notes in `outputs/review/` |
| `examples/` | An invented order to try |
| `demo/` | The demo video |
| `scripts/` | The helper behind `make samples` |
| `CLAUDE.md`, `.claude/skills/` | Project rules and step-by-step guides for Claude Code |
| `.github/workflows/` | Runs `make check` on every pull request and push to `main` |

## How it fits together

```
file -> document.py -> llm.py -> document.py -> checks.py -> confidence.py -> report.py
        text, images   values    OCR of the     rules        scores,          JSON and
                       + quotes  quoted pages                needs_review     review note

        pipeline.py runs these steps, from llm.py to confidence.py
        checks.py and confidence.py test the evidence with the modules from evidence.py
        to approval.py in the table below
```

| File | Job |
|---|---|
| `cli.py` | The command: input, output and exit codes |
| `pipeline.py` | The order of the steps |
| `document.py` | Reads files. The only module that runs Poppler and Tesseract |
| `prompt.md` | The instructions to the model |
| `llm.py` | The endpoint settings, the request and its fallbacks. The only module that uses the network |
| `models.py` | What the model returns and what the tool prints |
| `evidence.py` | Finds the model's quotes on the page |
| `values.py` | Tests whether the printed words state a figure, number or name |
| `dates.py` | Tests whether they state a date, and whether day and month could be swapped |
| `choices.py` | Reads printed options, such as `[X] Approved [ ] Rejected` |
| `direction.py` | Works out from the print whether a change is an increase or a decrease |
| `approval.py` | Decides what signatures and wording show about approval |
| `checks.py` | The validation rules |
| `confidence.py` | The scores and the review decision |
| `report.py` | JSON and the review note |

## Changing the code

1. Run `make check` before you commit. It is free and needs no key.
2. For a new rule, follow [`add-validation-rule`](.claude/skills/add-validation-rule/SKILL.md).
3. For a new model or prompt, follow [`change-model-or-prompt`](.claude/skills/change-model-or-prompt/SKILL.md). Tests cannot show whether a model reads well, so this needs `make eval`.

The guides are short and useful without Claude Code too.

## Privacy

Document text and page images are sent to the endpoint you configure. Anthropic keeps API data for up to 30 days with the default model.
