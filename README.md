# ClaimCheck

Reads a hospital bill PDF, checks every line against a health insurance policy, and says what is payable and why. Anything it is not sure about waits for a person.

![A bill where the model settled some lines and held others](docs/review.png)

## The problem

After a hospital stay, the insurer often pays less than the bill. The reasons sit in different parts of a long policy: a daily room limit, a list of items that are never covered, a co-pay, waiting periods. One of them surprises many people: if the room costs more than the limit, the surgeon's and theatre charges are cut too, in the same proportion.

ClaimCheck does that work line by line and names the clause behind each cut.

## How it works

1. **Read.** Pull the header and lines from the PDF. Three bill layouts are supported. If the lines don't add up to the printed total, or the page is a scan, the whole claim goes to a person.
2. **Sort.** Put each line in a category. Known phrases are matched first. For new wording, a small language model that runs on your own computer suggests a category and how sure it is. The line is held if the model is unsure, if it disagrees with the phrase match, or if it thinks the item should not be paid.
3. **Decide.** Apply the policy rules in plain Python. Money is kept in whole paise.
4. **Review.** A person settles the held lines. Each decision goes into a log with a name and time. A new wording can be remembered for later bills.

The result shows what is payable now, and the most it could be if every held line is allowed.

The rules come from a published [Arogya Sanjeevani policy wording](https://www.icicilombard.com/docs/default-source/default-document-library/arogya-sanjeevani8c0007ff45fd68ff8a0df0055fa7613a.pdf) and [IRDAI circular 151/06/2020](https://taxguru.in/?p=725992) (read through a TaxGuru copy), which limits what may be cut in proportion.

## The model

A line's text is turned into numbers in two ways: its meaning, from the pre-trained model all-MiniLM-L6-v2, and its spelling, from short letter patterns. A logistic regression trained on 2,059 labelled names picks the category. Bill text never leaves the computer.

The model may only settle a line when it is at least 95.1% sure. That limit was set on separate tuning data so that 98% of its own answers were right there. It never does arithmetic, and it can never refuse payment on its own.

## Results

### Real wording the model had not seen

898 names of tests, procedures, medicines and other items, mostly from government lists ([sources](data/SOURCES.md)). They were kept out of training. Run `python evaluation/wordings.py`.

| | Rules only | Rules and model |
|---|---|---|
| Decided without a person | 312 (35%) | 611 (68%) |
| Of those, right | 294 (94.2%) | 598 (97.9%) |
| Wrong | 18 | 13 |
| Held for a person | 586 | 287 |

### Whole bills

80 **synthetic** bills, 40 with everyday wording and 40 with new wording. Run `python evaluation/run.py`.

| | Lines held | Avoidable | Planned problems caught | Clean bills finished alone |
|---|---|---|---|---|
| Everyday wording, rules only | 16 of 371 | 0 | 20 of 20 | 20 of 20 |
| Everyday wording, with model | 23 of 371 | 7 | 20 of 20 | 16 of 20 |
| New wording, rules only | 180 of 383 | 164 | 20 of 20 | 0 of 20 |
| New wording, with model | 152 of 383 | 136 | 20 of 20 | 0 of 20 |
| New wording, bills 21-40, with model | 69 of 190 | 62 | 10 of 10 | 0 of 10 |
| The same bills, after a reviewer settled bills 1-20 | 7 of 190 | 0 | 10 of 10 | 10 of 10 |

No line was sorted wrongly in these runs, and every finished bill was within Rs. 1 of the expected amount.

What this shows, and what it doesn't:

- The model helps a lot on real names from official lists, and only a little on the short, abbreviated wording in the test bills ("Regn. Fee", "O.T. Rent"). It has seen few examples like that.
- It makes everyday bills slightly slower to finish. It disagreed with the correct rule on "Surgical Gloves", so those lines were held.
- It is weak on the small categories: of the 28 not-covered and bundled items in the test, it got 2 right and 2 wrong, and held 24.
- On the tuning data, letter patterns alone did almost as well as both views together (90% against 91% top guess). The meaning model adds a little.
- The memory result repeats wordings a reviewer already settled. It is not the model understanding new words.
- The bills were written together with the program. Real bills will be messier.
- The first count of the test split treated cosmetic items as decided. ClaimCheck always holds those, so the count was corrected for both columns. The model and its limit were not changed.

## Run it

```
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
uvicorn claimcheck.app:app
```

Open http://127.0.0.1:8000 and upload a bill from `data/bills`. The matching `.json` has the policy details to type in.

`python -m pytest` runs the tests. `python tools/make_bills.py` makes the bills again, and `python tools/train_model.py` trains the model again. The first run downloads the language model (about 80 MB).

## Limits

- One policy, and only the rules listed in `data/policy.json`. The item lists hold common Annexure A entries, not all of them.
- It assumes the hospital charges different rates for different rooms. If not, the proportionate cut should not apply.
- It does not check for pre-existing diseases, stays under 24 hours or most of the policy's other exclusions.
- Cataract claims are treated as one eye.
- There is no login. Run it on your own computer and don't upload real patient bills.
- This is a learning project, not insurance advice.
