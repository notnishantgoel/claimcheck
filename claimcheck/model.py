"""A small language model that suggests a category when the wording is new.

Two views of the text go into one logistic regression:
  meaning   all-MiniLM-L6-v2 vectors ("haemogram" is near "blood test")
  spelling  short letter patterns (drug brands look like drug brands)
It returns a category and how sure it is. It never touches money, and `decide` below says
what the model is allowed to settle by itself.
"""
import json
from functools import lru_cache
from pathlib import Path

import numpy as np

from .classify import classify
from .embed import embed
from .engine import LABELS

FILES = Path(__file__).parent / "weights"


@lru_cache(maxsize=1)
def _load():
    from sklearn.feature_extraction.text import TfidfVectorizer
    info = json.loads((FILES / "classifier.json").read_text())
    numbers = np.load(FILES / "classifier.npz")
    spelling = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), sublinear_tf=True, vocabulary=info["patterns"])
    spelling.idf_ = numbers["idf"].astype(np.float64)
    return info, numbers, spelling


def threshold():
    return _load()[0]["threshold"]


def suggest(texts):
    """Return [(category, sureness from 0 to 1)] for each text."""
    if not texts:
        return []
    info, numbers, spelling = _load()
    letters = spelling.transform(texts)
    meaning = embed(texts)
    size = meaning.shape[1]
    scores = meaning @ numbers["weights"][:, :size].T + letters @ numbers["weights"][:, size:].T + numbers["bias"]
    odds = np.exp(scores - scores.max(1, keepdims=True))
    odds /= odds.sum(1, keepdims=True)
    return [(info["categories"][row.argmax()], float(row.max())) for row in odds]


def decide(text, suggestion, limit):
    """Join the rule and the model. Returns (category or "unknown", why)."""
    ruled, why = classify(text)
    category, sure = suggestion
    percent = f"{sure:.0%} sure"
    guess = LABELS[category]
    if ruled != "unknown":
        if ruled not in _load()[0]["categories"] or ruled == category or sure < 0.5:
            return ruled, why
        return "unknown", f"the wording rule says {LABELS[ruled]}, but the model says {guess} ({percent})"
    if sure < limit:
        return "unknown", f"the model's best guess is {guess}, but it is only {percent}"
    if category == "list1":
        # Refusing to pay is a person's call, so the model may only propose it.
        return "unknown", f"the model thinks it is on the not-covered list ({percent}); a person must confirm"
    return category, f"model, {percent}"


@lru_cache(maxsize=4096)
def _suggest_one(text):
    return suggest([text])[0]


def read(texts):
    """Category and reason for each description, using rules and model together."""
    limit = threshold()
    return [decide(text, _suggest_one(text), limit) for text in texts]
