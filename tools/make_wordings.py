"""Build data/wordings.csv: real bill wordings, each with a category and a split.

    python tools/make_wordings.py CGHS.csv IRDAI.csv MEDICINES.csv IMPLANTS.json

See data/SOURCES.md for where the four files come from. The category comes from the source
(the section a name is listed under), never from ClaimCheck. Names that start with the same
two words stay in one split, so near copies can't sit in both training and test.
"""
import csv
import hashlib
import json
import random
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from claimcheck.classify import ANNEXURE, MAIN

OUT = Path(__file__).parent.parent / "data" / "wordings.csv"
LISTS = {"list_i": "list1", "list_ii": "list2", "list_iii": "list3", "list_iv": "list4"}


def split_for(name, category):
    words = re.findall(r"[a-z0-9]+", name.lower())
    key = " ".join(words[:1 if category == "medicine" else 2])
    bucket = int(hashlib.sha256(key.encode()).hexdigest(), 16) % 10
    return "test" if bucket < 2 else "tune" if bucket < 4 else "train"


def main(cghs, irdai, medicines, implants):
    rows = {}

    def add(name, category, source):
        name = re.sub(r"\s+", " ", name).strip(" .-")
        if len(name) > 2:
            rows.setdefault(name.lower(), (name, category, source))

    for row in csv.DictReader(open(irdai, encoding="utf-8-sig")):
        prefix = re.match(r"list_(iv|iii|ii|i)(?=_|$)", row["list_id"])
        if prefix:
            add(row["name"], LISTS[prefix.group(0)], "IRDAI Annexure A")
    # The CGHS sheet files cost-of-implant rows under "procedure", so implants go in first.
    for row in json.load(open(implants))["r"]:
        if row[2] == 16:
            add(row[1], "implant", "CGHS 2025 implants")
    kinds = {"consultation": "professional", "laboratory": "diagnostics", "radiology": "diagnostics",
             "procedure": "procedure"}
    for row in csv.DictReader(open(cghs, encoding="utf-8-sig")):
        category = kinds.get(row["service_type"])
        if category == "procedure" and "nvestigation" in row["specialty"]:
            category = "diagnostics"
        if category and "health check" not in row["specialty"].lower():
            add(row["name"], category, "CGHS 2025")
    names = sorted({row["name"] for row in csv.DictReader(open(medicines, encoding="utf-8"))})
    for name in random.Random(5).sample(names, 1500):
        add(name, "medicine", "Indian Medicine Dataset")
    # The rule phrases are known from the start, so they may only be used for training.
    known = {phrase: category for table in (ANNEXURE, MAIN) for category, phrases in table.items() for phrase in phrases}
    rows = {key: row for key, row in rows.items() if key not in known}
    with OUT.open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["name", "category", "source", "split"])
        for name, category, source in rows.values():
            writer.writerow([name, category, source, split_for(name, category)])
        for phrase, category in known.items():
            if category in {row[1] for row in rows.values()}:
                writer.writerow([phrase, category, "ClaimCheck phrase list", "train"])
    print(len(rows) + len(known), "wordings")


if __name__ == "__main__":
    main(*sys.argv[1:])
