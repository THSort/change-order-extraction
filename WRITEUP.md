# Write-up

## The idea

AI models are good at reading messy documents, but they can be wrong and sound sure. So I split the job in two: **the model reads and quotes, and ordinary code decides how far to trust it.**

1. The model gets each page as text and as an image. The text layer misses signatures and ticks, and digits are easy to misread in an image, so it needs both.
2. For every value, it returns the exact words it came from.
3. OCR (Tesseract) reads the quoted pages again, as a second opinion.
4. Code looks for each quote on the page, then checks the totals, dates, plus or minus signs and signatures. It never changes a value.
5. Each field gets a confidence score based on that evidence. If a check fails or a score is below 0.70, the document goes to a person.

It's a fixed pipeline, not an agent, because the steps are the same for every document.

## What it found in the samples

| Sample | Result |
|---|---|
| CO-01, park irrigation | Review: the order is dated before its own contract |
| CO-02, bridge | Review: the new total is $16,000 lower than the document's own numbers add up to |
| CO-03, highway slope | Passed |
| CO-04, chiller replacement | Review: the text doesn't confirm whether 90 days are added or taken away |
| CO-05, utility crossing | Passed |
| CO-06, adult center | Review: the owner's box may have been signed by the contractor |

## Results

I tested on 13 documents: the six samples and seven I made up. The ones that depend on signatures ran three times, because reading ink is the least certain part. That makes 27 runs and 216 values.

| | Claude Opus 5.6 (default) | Claude Haiku 5.5 (smaller) |
|---|---|---|
| Correct values | 216 of 216 | 195 of 216 |
| Wrong amount, status or order number that slipped through | 0 | 0 |
| Runs on good documents flagged for no reason | 0 of 16 | 10 of 16 |

The Opus numbers are from the final code. I ran Haiku just before the last rule changes, so its numbers could be slightly different now.

## Do the confidence scores mean something?

Yes, as a ranking of what to check first. They aren't probabilities: 0.95 does not mean 95%.

The default model made no mistakes, so it can't show whether low scores catch them. That's why I also ran the smaller model:

- **Scores of 0.70 or more:** 10 of 194 values were wrong (5%).
- **Scores below 0.70:** 11 of 22 were wrong (50%).

The weakest score was 0.90, which means "not in the document". It was wrong 4 times out of 17.

I also damaged clean orders on purpose: I removed fields, broke a total, blurred a page and added an instruction to the AI in the text. The default model still read every value correctly. The broken total, the blurred page and the missing amount, date and approval all went to review.

**This isn't proof.** The test set is small, and I built and tuned the tool while looking at these samples. Real calibration would need a few hundred labelled change orders that the tool has never seen.

## Where it can go wrong

- **Right words, wrong place.** This is the biggest risk. A quote proves the words are printed, not that they're the right ones. The smaller model once took the date and order number from a cover memo, and those wrong values scored well. Only other problems in that document sent it to review.
- **Signatures.** On a PDF, only the model can see ink, so nothing double-checks it. An unsigned order could pass as approved at 0.75.
- **Hidden text.** If a PDF's text layer and its image show different numbers, the score drops to 0.85 but nothing is flagged.
- **Dates like 03/04/2025** are read month first, unless other dates in the document show otherwise.
- **Unusual wording.** The rules are in English and cover the phrasing I thought of. A review of the code found wording my tests had missed. I fixed those cases and added tests, but there are probably more.
- **Endpoints that ignore images without saying so.** The tool can't tell.

## Choices you may disagree with

- **`requested_by` is often null.** I only fill it in if the document shows who asked, not who probably did.
- **Bid and project numbers don't count as contract numbers**, so four samples have none.
- **An amount with no clear plus or minus goes to review.** Most are increases, but guessing the sign wrong is expensive.
- **Hand-signed approvals can pass without review.** I allowed this after 15 runs on five unapproved documents gave no false approval. A new model should pass the same test first.
- **I added one setting, `LLM_MODEL`,** because every request has to name a model.

## What I'd do next

Test on real change orders it hasn't seen. Then add a second model to double-check the amount and approval, and spot-check documents that were *not* flagged. I left out splitting files that hold several orders; those go to review.

## Use of AI

I built this with Claude Code. The expected answers for the samples came from two separate AI readings of all 36 pages, compared with each other.
