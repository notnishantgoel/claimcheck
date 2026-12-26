"""Compare rules alone with rules plus model on real wordings the model never saw.

    python evaluation/wordings.py          the test split
    python evaluation/wordings.py tune     the split used for choices while building
"""
import csv
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
from claimcheck.classify import classify
from claimcheck.engine import LABELS
from claimcheck.model import decide, suggest, threshold


def outcome(answer, truth):
    # The engine also holds cosmetic items and supplements, so those answers never decide money.
    return "held" if answer not in LABELS else "right" if answer == truth else "wrong"


def main(split="test"):
    rows = [r for r in csv.DictReader(open(ROOT / "data" / "wordings.csv")) if r["split"] == split]
    names = [r["name"] for r in rows]
    limit, suggestions = threshold(), suggest(names)
    methods = {"rules only": [classify(n)[0] for n in names],
               "rules and model": [decide(n, s, limit)[0] for n, s in zip(names, suggestions)]}
    out = {"wordings": len(rows), "model top guess right": sum(s[0] == r["category"] for s, r in zip(suggestions, rows))}
    for method, answers in methods.items():
        n = Counter(outcome(a, r["category"]) for a, r in zip(answers, rows))
        out[method] = dict(n)
        by = {}
        for a, r in zip(answers, rows):
            by.setdefault(r["category"], Counter())[outcome(a, r["category"])] += 1
        out[method + " by category"] = {k: dict(v) for k, v in by.items()}
    print(json.dumps(out, indent=1))
    if split == "tune":
        for a, r in zip(methods["rules and model"], rows):
            if outcome(a, r["category"]) == "wrong":
                print(r["name"], "|", r["category"], "->", a)
    else:
        (ROOT / "evaluation" / "wordings.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:])
