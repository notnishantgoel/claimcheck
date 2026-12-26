# ClaimCheck

Reads a hospital bill PDF, checks every line against a health insurance policy, and says what is payable and why. Anything it is not sure about waits for a person.

![A bill with one line waiting for a person](docs/review.png)

## The problem

After a hospital stay, the insurer often pays less than the bill. The reasons sit in different parts of a long policy: a daily room limit, a list of items that are never covered, a co-pay, waiting periods. One of them surprises many people: if the room costs more than the limit, the surgeon's and theatre charges are cut too, in the same proportion.

ClaimCheck does that work line by line and names the clause behind each cut.

## How it works

1. **Read.** Pull the header and lines from the PDF. Three bill layouts are supported. If the lines don't add up to the printed total, or the page is a scan, the whole claim goes to a person.
2. **Sort.** Put each line in a category by matching known phrases. If nothing matches, or two categories fit, the line is held.
3. **Decide.** Apply the policy rules in plain Python. Money is kept in whole paise.
4. **Review.** A person settles the held lines. Each decision goes into a log with a name and time. A new wording can be remembered for later bills.

The result shows what is payable now, and the most it could be if every held line is allowed.

The rules come from a published [Arogya Sanjeevani policy wording](https://www.icicilombard.com/docs/default-source/default-document-library/arogya-sanjeevani8c0007ff45fd68ff8a0df0055fa7613a.pdf) and [IRDAI circular 151/06/2020](https://taxguru.in/?p=725992) (read through a TaxGuru copy), which limits what may be cut in proportion.

## Results

All bills are **synthetic**. `python evaluation/run.py` reproduces every number here.

| | Standard wording | New wording, bills 1-20 | New wording, bills 21-40 | Bills 21-40 after review of 1-20 |
|---|---|---|---|---|
| Bills | 40 | 20 | 20 | 20 |
| Lines read correctly | 371 of 371 | 193 of 193 | 190 of 190 | 190 of 190 |
| Lines decided without a person | 355 | 97 | 106 | 183 |
| Of those, wrong category | 0 | 0 | 0 | 0 |
| Lines held for a person | 16 | 96 | 84 | 7 |
| Planned problems caught | 20 of 20 | 10 of 10 | 10 of 10 | 10 of 10 |
| Clean bills finished without a person | 20 of 20 | 0 of 10 | 0 of 10 | 10 of 10 |
| Payable amount within Rs. 1 | 20 of 20 | none finished | none finished | 10 of 10 |

What this shows, and what it doesn't:

- On wording it has never seen, it holds about half the lines. It asks instead of guessing, so nothing was sorted wrongly, but no bill got through alone.
- The last column repeats the wordings a reviewer already settled. It shows that remembering works, not that the program understands new words.
- The bills, their wording and the program were written together. Real bills will be messier, so expect lower numbers.
- Line counts leave out the scanned bills, which are held whole.

## Run it

```
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
uvicorn claimcheck.app:app
```

Open http://127.0.0.1:8000 and upload a bill from `data/bills`. The matching `.json` has the policy details to type in.

`python -m pytest` runs the tests. `python tools/make_bills.py` makes the bills again.

## Limits

- One policy, and only the rules listed in `data/policy.json`. The item lists hold common Annexure A entries, not all of them.
- It assumes the hospital charges different rates for different rooms. If not, the proportionate cut should not apply.
- It does not check for pre-existing diseases, stays under 24 hours or most of the policy's other exclusions.
- Cataract claims are treated as one eye.
- There is no login. Run it on your own computer and don't upload real patient bills.
- This is a learning project, not insurance advice.
