---
name: change-model-or-prompt
description: Use when changing prompt.md, the default model or LLM_MODEL, the endpoint, or the fields the model returns, and when reading or comparing evaluation scorecards.
---

# Change the model or the prompt

Tests replay fake replies, so `make check` cannot show whether a new prompt or model reads documents well. Only `make eval` can.

## Before you start

- **Ask before spending.** Each `make eval` is about 38 paid calls. Say how many runs you need.
- **Change one thing at a time.** With a new prompt and a new model together, you cannot tell which one caused a difference. Measure one, commit it, then measure the other.
- **Check the baseline.** `PROMPT_VERSION` in `llm.py` is a hash of the prompt and the model's schema. If it differs from `prompt` in the scorecard, or the rules have changed since, measure again before you compare.

## Measure

```bash
LLM_MODEL=<model> make eval
```

This replaces `eval/scorecards/<model>.json`, so commit the old one first. The six samples count only if their PDFs are in `samples/`. The eval prints any file it skipped.

Read these together, because flagging everything or nothing makes either one perfect:

1. Wrong amount, status or order number that was **not** flagged. This must be 0.
2. Clean runs flagged by mistake. This must not rise.

Then check the damaged documents and `failed`. A failed run is not a pass.

## A new model must earn trust in signatures

Only the model can see ink on a PDF. `SIGNED_BY_HAND` in `confidence.py` is above the review threshold because the default model gave no unflagged false approval in repeated runs of unapproved documents.

For a new default model, measure it with `SIGNED_BY_HAND` unchanged. The eval repeats its signature documents three times. If any unapproved document comes back as `approved` without review, set `SIGNED_BY_HAND` to `UNSURE`, so that a person checks every hand-signed approval. Use `UNSURE` for a model you have not measured too.

## Finish

1. For a new default, update `DEFAULT_MODELS` in `llm.py`, its test, and the README.
2. If the fields printed in the JSON changed, run `make schema`.
3. Run `make samples` and read the diff of `outputs/`.
4. Update the results in `WRITEUP.md` with the model, the date and any case that got worse.
