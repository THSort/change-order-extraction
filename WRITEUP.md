# Write-up

## Approach

**The model reads and quotes. Code decides how far to trust it.**

1. Poppler extracts each page's text and renders it as an image. Both go to the model, because each misses things: text loses signatures, ticks and strike-outs, and images make digits easier to misread.
2. One request returns each value with the exact words it came from. For amounts and days, the model gives the printed figure and a direction, and code applies the sign.
3. Tesseract reads each quoted page again. A quote is then looked up in two independent readings.
4. Rules check totals, dates, direction, number labels and signatures. They never change a value. Where they can, they work out the answer from the print alone and compare it with the model's.
5. Each field gets the lowest score its evidence allows. The model is never asked how confident it is.

**An example.** CO-02 prints a change of -17,180.23 and a new total of 643,655.00. The total should be 659,655.00. The tool keeps the change, which its line items support, lowers its confidence and asks a person which figure is wrong.

**OCR is a check, not a source.** On CO-03 the built-in text reads "STI\BILIZE SIDPE" where Tesseract reads "STABILIZE SLOPE". On CO-04 the text reads 2,548,186.00 where Tesseract reads "27548,186.00". Neither is reliable alone, so agreement raises a score and one miss does not force a review.

**It is a pipeline, not an agent.** The steps never vary, so there is nothing for an agent to decide.

## Results

`make eval` runs 13 labelled documents: the six samples, six invented PDFs and one invented text. The seven that turn on signatures run three times, which gives 27 runs of 8 scored fields. Descriptions are not scored.

| | Claude Opus 5.6 (default) | Claude Haiku 5.5 (much smaller) |
|---|---|---|
| Correct values | 216 of 216 | 195 of 216 |
| Wrong amount, status or order number, not flagged | 0 | 0 |
| Clean runs flagged by mistake | 0 of 16 | 10 of 16 |

I measured this on 24 December 2026, before the latest rule changes, and cannot repeat it until my API limit resets on 1 January 2027. The prompt has not changed since. One result is known to differ: an order with its date removed now goes to review.

On the samples, CO-01, 02, 04 and 06 go to review, each for one named reason. CO-03 and CO-05 pass.

## Do the confidence scores mean something?

They rank risk. They are **not** calibrated probabilities, and 0.95 does not mean 95%.

**Wrong answers score lower.** The default model made no errors in the final run, which says nothing about its scores. So I ran the same evaluation on a smaller model that does make errors:

| Score | Right | Wrong |
|---|---|---|
| 0.95 | 136 | 3 |
| 0.90 | 13 | 4 |
| 0.85 | 17 | 0 |
| 0.75 | 18 | 3 |
| 0.60 | 8 | 8 |
| 0.30 | 3 | 3 |

Above the review threshold, 10 of 194 values were wrong (5%). Below it, 11 of 22 were (50%).

**Scores react to damage.** I ran nine edits of a clean text, one control and one blurred scan. The edits are removed fields, a reversed direction, a broken total, a competing price, an approval that belongs to another order, and an instruction telling the AI to change the amount.
- The smaller model got every value right in all 11. The broken total, the missing amount, the missing approval and the blurred page went to review.
- The default model did the same on the ten texts. The blurred page gave no result, because my API account reached its usage limit.

**What this does not show**
- Repeated runs of the same document are not independent, and the counts are small.
- I wrote the rules after seeing the samples, and adjusted the prompt and one score after early evaluation runs. These are development results. I have not tested on unseen real change orders.
- Even six out of six correct documents is consistent with a true error rate as high as 39%.
- The invented signatures are tidier than real ones.

Real calibration needs a few hundred labelled orders from your own mix, repeated for each model. Reviewer corrections would supply them.

## Failure modes

**Seen**
- The smaller model often returned no approval status when a form was unsigned or signed only by hand. This goes to review.
- It took the date and order number from CO-03's cover memo. The quotes were real, so the wrong values scored well, and only other problems in the document triggered review. **A quote proves that words are printed, not that they are the right words.** This is the main remaining risk.
- A code review found wrong answers that my evaluation had missed because no test document used that wording: "increased by ... Dollars ($12,000.00)" could pass as a decrease, a tick printed after its label confirmed the wrong option, and one OCR reading of a scan was counted as two. Each is fixed and has a test. Others like them probably remain.
- Early prompts treated an attached price as a request, and once shortened a project name.

**Expected, not seen**
- **Signatures in a PDF are judged by the model alone.** OCR cannot confirm ink. If the model is wrong, or text in the document fools it, an unsigned order can pass as approved at 0.75. The one injected instruction I tried did not work, which proves little.
- When a page's own text and its OCR show different figures, nothing is flagged. The score only drops to 0.85, so a PDF with false hidden text could pass.
- An illegible signature in the wrong box could pass as valid.
- Numeric dates are read month-first. A day-first order that never reveals its format could be wrong at 0.75.
- An endpoint that silently ignores images cannot be detected.
- Direction and label rules are English only.

## Choices you may disagree with

- **`requested_by` is null unless the document shows who asked.** On CO-01, 04 and 05 the contractor or a department is likely, but not stated.
- **Project and bid numbers are not contract numbers**, so four samples have a null `contract_number`. A contract number whose label is not directly before it, as in a table with a header row, goes to review.
- **An amount with no sign, direction word or matching totals goes to review**, even though most such amounts are increases. A wrong sign is too costly to assume.
- **A missing date, amount, order number, project name, description or approval status goes to review.** The null may be right, but every order should have these, so a person should look.
- **Hand-signed approvals can pass without review.** They were always flagged until 15 runs of five unapproved documents gave no unflagged false approval. A new model should pass the same test first.
- **`LLM_MODEL` is an addition**, because a request needs a model name.

## What I left out

A second model for cross-checking, cloud OCR, splitting files that hold several orders, and any queue or review screen. At higher volume I would add a second reader for amount and approval first, then random checks of documents that were *not* flagged.

## Use of AI

I built this with Claude Code. The reference answers came from two independent AI readings of all 36 pages, which were then compared.
