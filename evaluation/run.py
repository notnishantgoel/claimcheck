"""Measure ClaimCheck on the synthetic bills.

    python evaluation/run.py
"""
import json
import statistics
import sys
import time
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from claimcheck.classify import classify  # noqa: E402
from claimcheck.engine import LABELS, Cover, check  # noqa: E402
from claimcheck.model import read
from claimcheck.reader import read_bill  # noqa: E402


def measure(folder, first=1, last=999, learned=None, reader=None):
    n, wrong, missed_read, times = Counter(), [], [], []
    for path in sorted(folder.glob("*.json"))[first - 1:last]:
        truth = json.loads(path.read_text())
        start = time.perf_counter()
        bill = read_bill(path.with_suffix(".pdf"))
        cover = Cover(truth["sum_insured"] * 100, truth["balance"] * 100, date.fromisoformat(truth["policy_start"]))
        result = check(bill, cover, learned=learned, reader=reader)
        times.append(time.perf_counter() - start)
        n["bills"] += 1
        problem = truth["problem"]
        if problem == "scanned":
            n["planned"] += 1
            n["caught"] += result.state == "needs_review"
            continue
        n["lines"] += len(truth["lines"])
        # The grouped layout reorders lines, so match on content rather than position.
        left = list(truth["lines"])
        pairs = []
        for verdict, line in zip(result.verdicts, bill.lines):
            match = next((x for x in left if (x["description"], x["qty"], x["rate"] * 100, x["amount"] * 100)
                          == (line.description, line.qty, line.rate, line.amount)
                          and (not x["planned_review"] or verdict.status == "review")), None)
            match = match or next((x for x in left if x["description"] == line.description
                                   and x["amount"] * 100 == line.amount and x["qty"] == line.qty), None)
            if match is None:
                missed_read.append((truth["bill_no"], line.description))
                continue
            left.remove(match)
            pairs.append((verdict, match))
            n["read"] += 1
        for verdict, line in pairs:
            if verdict.status == "review":
                n["sent_to_person"] += 1
                n["sent_needlessly"] += not line["planned_review"]
            else:
                n["auto"] += 1
                if verdict.category != line["category"] or line["planned_review"]:
                    wrong.append((truth["bill_no"], line["description"], line["category"], verdict.category))
        if problem:
            n["planned"] += 1
            planned = [v for v, x in pairs if x["planned_review"]]
            caught = all(v.status == "review" for v in planned) if planned else bool(result.claim_holds)
            n["caught"] += caught
            if not caught:
                wrong.append((truth["bill_no"], "planned problem missed", problem, result.state))
        else:
            n["clean"] += 1
            if result.state == "decided":
                n["finished_alone"] += 1
                # The engine rounds each line; the check rounds once. They may differ by a few paise.
                right = abs(result.payable - truth["expected_payable"] * 100) < 100
                n["payable_right"] += right
                if not right:
                    wrong.append((truth["bill_no"], "payable", truth["expected_payable"], result.payable / 100))
    return {**n, "auto_wrong": sum(1 for w in wrong if w[1] not in ("payable", "planned problem missed")),
            "median_ms": round(statistics.median(times) * 1000)}, wrong, missed_read


def reviewed_wordings(folder, first, last):
    """Pretend a reviewer correctly sorted every unknown wording on these bills."""
    learned = {}
    for path in sorted(folder.glob("*.json"))[first - 1:last]:
        for line in json.loads(path.read_text())["lines"]:
            if line["category"] in LABELS and classify(line["description"])[0] == "unknown":
                learned[line["description"].lower()] = line["category"]
    return learned


def main():
    report = {}
    unseen = ROOT / "data" / "bills" / "unseen"
    learned = reviewed_wordings(unseen, 1, 20)
    standard = ROOT / "data" / "bills" / "standard"
    runs = {
        "everyday wording, rules only": (standard, 1, 40),
        "everyday wording, rules and model": (standard, 1, 40, None, read),
        "new wording, rules only": (unseen, 1, 40),
        "new wording, rules and model": (unseen, 1, 40, None, read),
        "new wording, bills 21-40, rules and model": (unseen, 21, 40, None, read),
        "new wording, bills 21-40, rules, model and reviewer memory from bills 1-20": (unseen, 21, 40, learned, read),
    }
    for name, arguments in runs.items():
        numbers, wrong, missed = measure(*arguments)
        report[name] = {"numbers": numbers, "mistakes": wrong, "misread": missed}
        g = lambda key: numbers.get(key, 0)  # noqa: E731
        print(f"\n{name}: {g('bills')} bills")
        print(f"  lines read correctly            {g('read')} of {g('lines')}")
        print(f"  lines decided without a person  {g('auto')} of {g('lines')}")
        print(f"  ... of those, wrong category    {g('auto_wrong')}")
        print(f"  lines sent to a person          {g('sent_to_person')} ({g('sent_needlessly')} were avoidable)")
        print(f"  planned problems caught         {g('caught')} of {g('planned')}")
        print(f"  clean bills finished alone      {g('finished_alone')} of {g('clean')}")
        print(f"  ... payable amount right within Rs. 1 {g('payable_right')} of {g('finished_alone')}")
        print(f"  median time per bill            {g('median_ms')} ms")
        for item in [*wrong, *missed]:
            print("   !", item)
    (ROOT / "evaluation" / "results.json").write_text(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
