---
name: review-change-order
description: Use when someone gives a change order PDF or text and wants it extracted, wants to know why it needs review, or asks whether it can be approved, paid or trusted.
---

# Review a change order

## 1. Run it

```bash
make extract FILE=<path>
```

If the key is not set, load `.env` as in step 3 of the README's setup. The command sends the document to the configured endpoint and usually costs one model call. JSON goes to stdout and the review note to stderr. Keep the file out of git.

If the file is missing or the command fails, say so and stop. Never fill in values by reading the document yourself.

## 2. Compare it with the document

Open the pages that the review note cites. For every reason in the note, find the printed words and say which reading they support.

Look at these even if `needs_review` is false, because the tool cannot fully confirm them:

- **Signatures.** On a PDF, only the model judges them. Check who signed and in which box.
- **The right form.** A quote proves that words are printed, not that they came from the order itself. Check that the date and number are not from a cover memo.
- **The sign.** Check that the amount adds or deducts as the form says.

## 3. Report

Give, in this order:

1. The change in one sentence: number, project, amount and days.
2. Approval status, and who has and has not signed.
3. Each thing a person must settle, with its page.
4. What the document does not state. A null is an answer, so do not guess.

**If they ask whether to pay or approve,** say what the document shows and leave the decision to them. The tool does not know whether the work was done, whether it was already paid, or whether the signer had authority.
