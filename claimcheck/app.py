"""Web app: upload a bill, see the decision for every line, settle the unclear ones.

    uvicorn claimcheck.app:app --reload
"""
import json
import os
import tempfile
from dataclasses import asdict
from datetime import date
from pathlib import Path

from fastapi import FastAPI, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from .classify import classify
from .engine import LABELS, POLICY, Cover, check
from .model import read
from .reader import Bill, Line, read_bill
from .store import Store

app = FastAPI(title="ClaimCheck")
store = Store(os.environ.get("CLAIMCHECK_DB", "claimcheck.db"))
MAX_BYTES = 5_000_000


def careful_read(descriptions):
    """Rules and model. If the model can't load, use the rules alone and hold more lines."""
    try:
        return read(descriptions)
    except (OSError, RuntimeError, ImportError):
        return [classify(text) for text in descriptions]


class Decision(BaseModel):
    target: str  # a line number, or the key of a claim-level hold
    action: str  # treat_as, reject, amount, waive or uphold
    value: str | int | None = None
    reviewer: str = "reviewer"
    remember: bool = False


def load(claim_id):
    row = store.claim(claim_id)
    if not row:
        raise HTTPException(404, "No such claim.")
    raw, cover = json.loads(row["bill"]), json.loads(row["cover"])
    lines = [Line(**line) for line in raw.pop("lines")]
    for name in ("admitted", "discharged"):
        raw[name] = date.fromisoformat(raw[name]) if raw[name] else None
    bill = Bill(**raw, lines=lines)
    cover = Cover(cover["sum_insured"], cover["balance"], date.fromisoformat(cover["policy_start"]))
    decisions = store.decisions(claim_id)
    result = check(bill, cover, {int(k): v for k, v in decisions.items() if k.isdigit()},
                   {k: v["action"] for k, v in decisions.items() if not k.isdigit()}, store.learned(claim_id), careful_read)
    return row, bill, cover, result


def view(claim_id):
    row, bill, cover, result = load(claim_id)
    return {"id": claim_id, "filename": row["filename"], "bill": asdict(bill), "cover": asdict(cover),
            "result": result.to_dict(), "log": store.log(claim_id), "labels": LABELS, "policy": POLICY["name"]}


@app.get("/")
def home():
    return FileResponse(Path(__file__).parent / "static" / "index.html")


@app.get("/api/claims")
def list_claims():
    out = []
    for row in store.claims():
        _, bill, _, result = load(row["id"])
        out.append({"id": row["id"], "bill_no": bill.bill_no or row["filename"], "state": result.state,
                    "billed": result.billed, "payable": result.payable})
    return out


@app.post("/api/claims")
def upload(file: UploadFile, sum_insured: int = Form(gt=0), balance: int = Form(ge=0), policy_start: date = Form()):
    data = file.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "The file is larger than 5 MB.")
    if not data.startswith(b"%PDF"):
        raise HTTPException(400, "Please upload a PDF.")
    with tempfile.NamedTemporaryFile(suffix=".pdf") as temp:
        temp.write(data)
        temp.flush()
        try:
            bill = read_bill(temp.name)
        except Exception as error:
            raise HTTPException(422, "This PDF could not be read.") from error
    raw = asdict(bill)
    for name in ("admitted", "discharged"):
        raw[name] = raw[name].isoformat() if raw[name] else None
    cover = {"sum_insured": sum_insured * 100, "balance": balance * 100, "policy_start": policy_start.isoformat()}
    claim_id = store.add_claim(file.filename, raw, cover)
    result = load(claim_id)[3]
    held = sum(v.status == "review" for v in result.verdicts) + len(result.claim_holds)
    store.write_log(claim_id, "ClaimCheck", f"Read {len(bill.lines)} lines. {held} item(s) need a person.")
    return view(claim_id)


@app.get("/api/claims/{claim_id}")
def get_claim(claim_id: int):
    return view(claim_id)


@app.post("/api/claims/{claim_id}/decisions")
def decide(claim_id: int, decision: Decision):
    _, bill, cover, result = load(claim_id)
    who = decision.reviewer.strip() or "reviewer"
    if decision.target.isdigit():
        line = next((x for x in bill.lines if x.number == int(decision.target)), None)
        if line is None or decision.action not in ("treat_as", "reject", "amount"):
            raise HTTPException(400, "Unknown line or action.")
        choice = {"action": decision.action, "value": decision.value}
        try:
            check(bill, cover, {line.number: choice}, reader=careful_read)
        except (ValueError, TypeError) as error:
            raise HTTPException(400, str(error)) from error
        before = result.verdicts[line.number - 1]
        store.decide(claim_id, decision.target, choice)
        what = {"reject": "rejected", "amount": "set an amount for", "treat_as": f"marked as {LABELS.get(decision.value)}"}
        store.write_log(claim_id, who, f"Line {line.number} ({line.description}): {what[decision.action]}. "
                                       f"It was held because: {before.reason}")
        if decision.remember and decision.action == "treat_as" and before.category == "unknown":
            store.learn(line.description, decision.value, claim_id)
            store.write_log(claim_id, who, f'Future bills will read "{line.description}" as {LABELS[decision.value]}.')
    else:
        if decision.action not in ("waive", "uphold") or decision.target not in {h["key"] for h in result.claim_holds}:
            raise HTTPException(400, "Unknown claim question or action.")
        store.decide(claim_id, decision.target, {"action": decision.action})
        store.write_log(claim_id, who, f"{decision.target.replace('_', ' ')}: "
                                       + ("cleared, claim continues." if decision.action == "waive" else "claim rejected."))
    return view(claim_id)


@app.delete("/api/learned/{wording}")
def forget(wording: str):
    store.forget(wording)
    return {"forgotten": wording}
