import json
from pathlib import Path

import pytest

BILLS = Path(__file__).parent.parent / "data" / "bills"


@pytest.fixture
def client(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    import claimcheck.app as web
    from claimcheck.store import Store
    monkeypatch.setattr(web, "store", Store(tmp_path / "test.db"))
    return TestClient(web.app)


def send(client, path):
    truth = json.loads(path.with_suffix(".json").read_text())
    form = {k: truth[k] for k in ("sum_insured", "balance", "policy_start")}
    return client.post("/api/claims", data=form, files={"file": (path.name, path.read_bytes(), "application/pdf")})


def bill_with(problem, folder="standard"):
    return next(p.with_suffix(".pdf") for p in sorted((BILLS / folder).glob("*.json"))
                if json.loads(p.read_text())["problem"] == problem)


def test_unknown_item_reviewed_logged_and_remembered(client):
    path = bill_with("mystery_item")
    claim = send(client, path).json()
    held = next(v for v in claim["result"]["verdicts"] if v["status"] == "review")
    answer = {"target": str(held["number"]), "action": "treat_as", "value": "medicine", "remember": True, "reviewer": "Asha"}
    done = client.post(f"/api/claims/{claim['id']}/decisions", json=answer).json()
    assert done["result"]["state"] == "decided"
    assert any(entry["who"] == "Asha" for entry in done["log"])
    assert send(client, path).json()["result"]["state"] == "decided"  # same wording on a later bill
    client.delete(f"/api/learned/{held['description']}")
    assert send(client, path).json()["result"]["state"] == "needs_review"


def test_scan_goes_to_a_person_and_pays_nothing(client):
    result = send(client, bill_with("scanned")).json()["result"]
    assert (result["state"], result["payable"]) == ("needs_review", 0)


def test_bad_input_is_refused(client):
    form = {"sum_insured": 100000, "balance": 100000, "policy_start": "2023-01-01"}
    assert client.post("/api/claims", data=form, files={"file": ("a.pdf", b"hello")}).status_code == 400
    assert client.post("/api/claims", data=form, files={"file": ("a.pdf", b"%PDF-broken")}).status_code == 422
    claim = send(client, bill_with("mystery_item")).json()
    bad = {"target": "1", "action": "treat_as", "value": "spaceship"}
    assert client.post(f"/api/claims/{claim['id']}/decisions", json=bad).status_code == 400
