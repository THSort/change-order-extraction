---
name: set-up-and-debug
description: Use when installing this project on a new computer, when a make command fails, or when an extraction gives an error, a warning, or a result that looks wrong.
---

# Set up and debug

Work through the layers in order. Each one depends on those above it, so stop at the first that fails and fix it before going on.

| Layer | Check | Costs |
|---|---|---|
| 1. System tools | `python3 --version` (3.11 or later), `pdftotext -v`, `tesseract --version` | free |
| 2. Install and code | `make check` | free |
| 3. Key and endpoint | `make extract FILE=examples/deductive-change.txt` | one model call |
| 4. PDF and OCR | `make extract FILE=eval/synthetic/signed.pdf` | one model call |

The install commands for each system are in the Setup section of `README.md`. Ask before installing system tools. Layers 3 and 4 use the user's API key, so ask before running them.

Expected results:

- Layer 3: `amount` is -14275 and `needs_review` is false.
- Layer 4: `amount` is 8650, `approval_status` is approved, and there is no `OCR check skipped` warning.

## The API key

The user puts the key in `.env` themselves, in their own editor. Never ask for it in the chat, and never open, print or edit `.env`. If a line in it is wrong, tell the user what to change. To check the settings without showing the key:

```bash
set -a; source .env; set +a
for name in LLM_API_KEY LLM_BASE_URL LLM_MODEL; do
  if printenv "$name" | grep -q .; then echo "$name is set"; else echo "$name is empty"; fi
done
echo "$LLM_BASE_URL" | sed 's#//[^/]*@#//#'
```

`make` does not read `.env`. Load it in the same shell command as `make extract`.

## Errors

| Message | Cause and fix |
|---|---|
| `LLM_API_KEY is not set` | `.env` is missing, empty or not loaded in this shell |
| `... refused the key` | The key is wrong, or belongs to a different endpoint than `LLM_BASE_URL` |
| `... is not available at ...` | The path in `LLM_BASE_URL` is wrong (Anthropic and OpenAI end in `/v1/`), or that endpoint does not offer the model |
| `Could not reach ...` | The host in `LLM_BASE_URL` is wrong, or there is no network |
| `Set LLM_MODEL to a model that ... offers` | Only Anthropic and OpenAI have a default model |
| `... rate limiting or the account is out of credit` | Check the account's credit and usage limit, or wait |
| `did not return a chat reply` | The URL answers, but it is not an OpenAI-compatible endpoint |
| `reply was invalid twice` | The model cannot follow the schema. Try a stronger one |
| `did not accept page images` | The model cannot see images, so every PDF goes to review. Use one that can |
| `... is not installed` | Layer 1 |
| `OCR check skipped on page ...` | Tesseract is missing or failed on that page. The result stands, but its scores are lower |
| `make setup` fails, or `.venv` is broken | Check the Python version, delete `.venv`, and run `make setup` again |

If the message is not here, find its text in `src/change_order/` and read the code that raises it.

## A result that looks wrong

Read the review note on stderr before the code. It shows each value with its page, its quote and the reason for a low score. Then find the step at fault:

| What you see | Where to look |
|---|---|
| The quote is not in the document, or comes from the wrong place | The model misread it: `prompt.md`, with `change-model-or-prompt` |
| The quote is right, but the score is 0.30 or 0.60 | A rule did not recognise the wording: `add-validation-rule` |
| The value is wrong and nothing was flagged | A missing rule: `add-validation-rule` |
| The page text is garbled | `document.py`. Compare it with `pdftotext -layout <file> -` |

Low scores are often correct. Compare with the document before you change a rule.

## Finish

Say which layers passed, what you changed on the computer, and what the user still has to do.
