"""Decide what is payable. All arithmetic is here, in whole paise, with no guessing.

Order of work:
  1. Problems with the whole claim (unreadable bill, waiting period) stop it for a person.
  2. Each line gets a category; unclear lines are held for a person.
  3. Room and ICU caps, then the proportionate cut, ambulance and cataract limits.
  4. Remaining sum insured, then the co-pay.
Held lines are never counted as payable. The result gives a range instead.
"""
import json
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path

from .classify import CATEGORIES, classify

POLICY = json.loads((Path(__file__).parent.parent / "data" / "policy.json").read_text())
# IRDAI circular 151/06/2020: medicines, consumables, implants, diagnostics and ICU are not cut in proportion.
PROPORTIONATE = {"professional", "procedure", "list3", "list4"}
LABELS = {
    "room": "room", "icu": "ICU", "nursing": "nursing", "professional": "doctor's fee",
    "procedure": "procedure", "diagnostics": "test or scan", "medicine": "medicine", "implant": "implant",
    "ambulance": "ambulance", "list1": "not-covered item", "list2": "part of room charges",
    "list3": "part of procedure charges", "list4": "part of treatment cost",
}


@dataclass
class Cover:
    sum_insured: int  # paise
    balance: int  # paise left this year
    policy_start: date


@dataclass
class Verdict:
    number: int
    description: str
    billed: int
    category: str
    status: str  # pay, cut, reject or review
    allowed: int
    reason: str
    clause: str = ""
    sorted_by: str = ""  # why it got this category: a phrase, the model or a reviewer


@dataclass
class Result:
    verdicts: list[Verdict] = field(default_factory=list)
    claim_holds: list[dict] = field(default_factory=list)
    adjustments: list[dict] = field(default_factory=list)
    billed: int = 0
    payable: int = 0  # safe to pay now
    payable_if_all_held_lines_pass: int = 0
    state: str = "decided"  # decided, needs_review or rejected

    def to_dict(self):
        return asdict(self)


def rupees(paise):
    whole, part = divmod(abs(paise), 100)
    digits = str(whole)
    if len(digits) > 3:
        head, tail = digits[:-3], digits[-3:]
        groups = []
        while head:
            groups.insert(0, head[-2:])
            head = head[:-2]
        digits = ",".join([*groups, tail])
    return f"Rs. {digits}" + (f".{part:02d}" if part else "")


def share(amount, numerator, denominator):
    """amount * numerator / denominator, rounded half up to a paisa."""
    return (2 * amount * numerator + denominator) // (2 * denominator)


def daily_cap(rule, sum_insured):
    return min(share(sum_insured, rule["percent_of_sum_insured"], 100), rule["max_per_day"] * 100)


def claim_holds(bill, cover, overrides):
    clauses = POLICY["clauses"]
    holds = [{"key": "bill", "reason": problem, "clause": ""} for problem in bill.problems]
    if bill.admitted:
        age = (bill.admitted - cover.policy_start).days
        months = ((bill.admitted.year - cover.policy_start.year) * 12 + bill.admitted.month
                  - cover.policy_start.month - (bill.admitted.day < cover.policy_start.day))
        condition = next((c for c in POLICY["specified_conditions"] if c in bill.diagnosis.lower()), None)
        if age < 0:
            holds.append({"key": "start", "reason": "Admission is before the policy started.", "clause": ""})
        elif age < POLICY["initial_wait_days"]:
            holds.append({"key": "initial_wait", "clause": clauses["initial_wait"],
                          "reason": f"Admitted {age} days after the policy started. The first 30 days cover only accidents."})
        elif condition and months < POLICY["specified_wait_months"]:
            holds.append({"key": "specified_wait", "clause": clauses["specified_wait"],
                          "reason": f'"{condition}" has a 24-month wait and this policy is {months} months old.'})
    return [hold for hold in holds if overrides.get(hold["key"]) != "waive"]


def check(bill, cover, line_decisions=None, claim_decisions=None, learned=None, reader=None):
    """line_decisions: {line number: {"action": "treat_as"|"reject"|"amount", "value": ...}}
    claim_decisions: {hold key: "waive"|"uphold"}
    learned: {description in lower case: category} from earlier reviews
    reader: turns a list of descriptions into [(category, why)]; the wording rules if not given"""
    line_decisions, claim_decisions = line_decisions or {}, claim_decisions or {}
    clauses = POLICY["clauses"]
    result = Result(billed=sum(line.amount for line in bill.lines))
    result.claim_holds = claim_holds(bill, cover, claim_decisions)
    seen = set()
    descriptions = [line.description for line in bill.lines]
    readings = reader(descriptions) if reader else [classify(text) for text in descriptions]
    for line, reading in zip(bill.lines, readings):
        verdict = _first_look(line, line_decisions.get(line.number), seen, learned or {}, reading)
        result.verdicts.append(verdict)

    _apply_room_rules(bill, cover, result, line_decisions)
    _cap_group(result, "ambulance", POLICY["ambulance_max"] * 100, "Ambulance limit for one hospital stay",
               clauses["ambulance"])

    low = _claim_total(bill, cover, result, include_held=False, record=True)
    high = _claim_total(bill, cover, result, include_held=True, record=False)
    if any(claim_decisions.get(hold["key"]) == "uphold" for hold in result.claim_holds):
        result.state, low, high = "rejected", 0, 0
    elif result.claim_holds:
        result.state, low = "needs_review", 0
    elif any(v.status == "review" for v in result.verdicts):
        result.state = "needs_review"
    result.payable, result.payable_if_all_held_lines_pass = low, high
    return result


def _first_look(line, decision, seen, learned, reading):
    clauses = POLICY["clauses"]
    category, why = reading
    if category == "unknown" and line.description.lower() in learned:
        category, why = learned[line.description.lower()], "a reviewer classified this wording before"
    verdict = Verdict(line.number, line.description, line.amount, category, "pay", line.amount,
                      f"Covered as {LABELS.get(category, category)} ({why}).", clauses["hospital_expenses"], why)

    def hold(reason, clause=""):
        verdict.status, verdict.allowed, verdict.reason, verdict.clause = "review", 0, reason, clause

    key = (line.description.lower(), line.qty, line.rate, line.amount)
    duplicate = key in seen
    seen.add(key)
    if decision:
        action, value = decision["action"], decision.get("value")
        if action == "reject":
            verdict.status, verdict.allowed, verdict.reason = "reject", 0, "Rejected by reviewer."
            verdict.clause = ""
            return verdict
        if action == "amount":
            if not 0 <= int(value) <= line.amount:
                raise ValueError("The allowed amount must be between zero and the billed amount.")
            verdict.allowed = int(value)
            verdict.status = "pay" if verdict.allowed == line.amount else "cut"
            verdict.reason, verdict.clause = "Amount set by reviewer.", ""
            return verdict
        if action != "treat_as" or value not in LABELS:
            raise ValueError("Unknown decision.")
        verdict.category = category = value
        verdict.reason = f"Reviewer marked it as {LABELS[value]}."
        verdict.sorted_by = "reviewer"
    elif line.amount <= 0:
        hold("The amount is zero or negative.")
    elif line.qty * line.rate != line.amount:
        hold(f"{line.qty} x {rupees(line.rate)} is not {rupees(line.amount)}.")
    elif duplicate:
        hold("Same item, quantity and amount as an earlier line. Possible double charge.")
    elif category == "unknown":
        hold(f"Not sure what this is: {why}.")
    elif category == "cosmetic":
        hold("Cosmetic treatment is covered only after an accident, burn or cancer.", clauses["cosmetic"])
    elif category == "supplement":
        hold("Supplements are covered only if a doctor prescribed them for this stay.", clauses["supplement"])
    if verdict.status == "pay":
        if category == "list1":
            verdict.status, verdict.allowed = "reject", 0
            verdict.reason, verdict.clause = f"On the policy's not-covered list ({why}).", clauses["list1"]
        elif category in ("list2", "list3", "list4"):
            verdict.reason = f"Counted as {LABELS[category]} ({why})."
            verdict.clause = clauses[category]
    return verdict


def _apply_room_rules(bill, cover, result, decisions):
    clauses = POLICY["clauses"]
    lines = {line.number: line for line in bill.lines}
    fixed = {number for number, decision in decisions.items() if decision["action"] == "amount"}
    active = [v for v in result.verdicts if v.status == "pay" and v.number not in fixed]
    ward = [v for v in active if v.category == "room"]
    icu = [v for v in active if v.category == "icu"]
    room_cap, icu_cap = daily_cap(POLICY["room"], cover.sum_insured), daily_cap(POLICY["icu"], cover.sum_insured)

    # The daily limit covers room, nursing and List II items together, so they share one pot.
    extras = [v for v in active if v.category in ("nursing", "list2")]
    pots = [(ward + (extras if ward else []), ward, room_cap, "Room, boarding and nursing", clauses["room"]),
            (icu + ([] if ward else extras), icu, icu_cap, "ICU", clauses["icu"])]
    for members, rate_lines, cap, name, clause in pots:
        if not rate_lines:
            continue
        left = cap * sum(lines[v.number].qty for v in rate_lines)
        for verdict in members:
            allowed = min(verdict.allowed, left)
            left -= allowed
            if allowed < verdict.allowed:
                verdict.status = "cut" if allowed else "reject"
                verdict.reason = f"{name} is limited to {rupees(cap)} a day in total."
                verdict.clause = clause
            verdict.allowed = allowed
    if extras and not ward and not icu:
        for verdict in extras:
            verdict.status, verdict.allowed = "review", 0
            verdict.reason = "Belongs to room charges, but the bill has no room line."

    rates = {lines[v.number].rate for v in ward}
    if not rates or max(rates) <= room_cap:
        return
    affected = [v for v in active if v.category in PROPORTIONATE]
    if len(rates) > 1 or icu:
        for verdict in affected:
            verdict.status, verdict.allowed = "review", 0
            verdict.reason = ("The patient stayed in rooms with different rates, and the bill does not say "
                              "which room this charge belongs to.")
            verdict.clause = clauses["proportionate"]
        return
    rate = rates.pop()
    for verdict in affected:
        verdict.allowed = share(verdict.allowed, room_cap, rate)
        verdict.status = "cut"
        verdict.reason = (f"The room cost {rupees(rate)} a day against a limit of {rupees(room_cap)}, "
                          "so this charge is cut in the same proportion.")
        verdict.clause = clauses["proportionate"]


def _cap_group(result, category, cap, name, clause):
    left = cap
    for verdict in result.verdicts:
        if verdict.category == category and verdict.status == "pay":
            allowed = min(verdict.allowed, left)
            left -= allowed
            if allowed < verdict.allowed:
                verdict.status = "cut" if allowed else "reject"
                verdict.allowed, verdict.reason, verdict.clause = allowed, f"{name}: {rupees(cap)}.", clause


def _claim_total(bill, cover, result, include_held, record):
    clauses = POLICY["clauses"]
    total = sum(v.allowed for v in result.verdicts)
    if include_held:
        total += sum(max(v.billed, 0) for v in result.verdicts if v.status == "review")
    steps = [("Total allowed on the lines", total, "")]
    if "cataract" in bill.diagnosis.lower():
        rule = POLICY["cataract"]
        cap = min(share(cover.sum_insured, rule["percent_of_sum_insured"], 100), rule["max"] * 100)
        if total > cap:
            steps.append((f"Cataract limit of {rupees(cap)} per eye", cap - total, clauses["cataract"]))
            total = cap
    if total > cover.balance:
        steps.append((f"Only {rupees(cover.balance)} of cover is left this year", cover.balance - total, ""))
        total = cover.balance
    copay = share(total, POLICY["copay_percent"], 100)
    steps.append((f"Co-pay of {POLICY['copay_percent']}%", -copay, clauses["copay"]))
    if record:
        result.adjustments = [{"label": label, "amount": amount, "clause": clause} for label, amount, clause in steps]
    return total - copay


__all__ = ["CATEGORIES", "LABELS", "Cover", "check", "rupees"]
