"""Train the category model on the "train" split and set its sureness limit on the "tune" split.

    python tools/train_model.py

The "test" split is not read here.
"""
import csv
import json
import sys
from pathlib import Path

import numpy as np
from scipy.sparse import csr_matrix, hstack
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
from claimcheck import model
from claimcheck.embed import embed

TARGET = 0.98  # share of the model's own decisions that must be right on the tune split


def main():
    rows = [r for r in csv.DictReader(open(ROOT / "data" / "wordings.csv")) if r["split"] != "test"]
    train = [r for r in rows if r["split"] == "train"]
    tune = [r for r in rows if r["split"] == "tune"]
    names, answers = [r["name"] for r in train], [r["category"] for r in train]
    spelling = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), min_df=2, sublinear_tf=True)
    letters = spelling.fit_transform(names)
    fit = LogisticRegression(C=50, max_iter=3000, class_weight="balanced")
    fit.fit(hstack([csr_matrix(embed(names)), letters]).tocsr(), answers)

    model.FILES.mkdir(exist_ok=True)
    patterns = {k: int(v) for k, v in spelling.vocabulary_.items()}
    np.savez_compressed(model.FILES / "classifier.npz", idf=spelling.idf_.astype(np.float32),
                        weights=fit.coef_.astype(np.float32), bias=fit.intercept_.astype(np.float32))
    info = {"categories": list(fit.classes_), "patterns": patterns, "threshold": 1.0}
    (model.FILES / "classifier.json").write_text(json.dumps(info))
    model._load.cache_clear()

    guesses = sorted(((sure, category == r["category"]) for r, (category, sure)
                      in zip(tune, model.suggest([r["name"] for r in tune]))), reverse=True)
    right = 0
    for count, (sure, ok) in enumerate(guesses, 1):
        right += ok
        if right / count >= TARGET:
            info["threshold"] = round(sure, 3)
    (model.FILES / "classifier.json").write_text(json.dumps(info))
    print("sureness limit", info["threshold"])


if __name__ == "__main__":
    main()
