"""Make synthetic hospital bills (PDF) with known answers (JSON).

    python tools/make_bills.py

Every hospital, patient and amount is invented. Two sets are made:
  standard/  40 bills using everyday wording
  unseen/    40 bills using wording that was written after classify.py was finished
Each bill has at most one planned problem, so we can check that it is caught.
"""
import json
import random
import shutil
from datetime import date, timedelta
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

OUT = Path(__file__).parent.parent / "data" / "bills"
NOTE = "SYNTHETIC BILL - made for software testing. Not a real hospital or patient."
# category: [(wording, low rupees, high rupees, max quantity)]
STANDARD = {
    "professional": [("Surgeon Fee", 8000, 40000, 1), ("Consultant Visit", 600, 1500, 5),
                     ("Anaesthetist Charges", 4000, 12000, 1)],
    "procedure": [("Operation Theatre Charges", 6000, 25000, 1), ("Dressing Charges", 300, 900, 3)],
    "diagnostics": [("Laboratory Investigations", 900, 6000, 1), ("X-Ray Chest PA View", 400, 900, 2),
                    ("MRI Scan", 5000, 9000, 1), ("ECG", 250, 500, 3)],
    "medicine": [("Pharmacy Charges", 3000, 18000, 1), ("Inj Ceftriaxone 1g", 90, 260, 10),
                 ("Tab Paracetamol 650mg", 2, 6, 20)],
    "implant": [("Implant - Titanium Plate", 12000, 45000, 1)],
    "ambulance": [("Ambulance Charges", 1200, 3500, 1)],
    "nursing": [("Nursing Charges", 300, 900, 1)],
    "list1": [("Surgical Gloves", 40, 90, 12), ("Attendant Charges", 300, 700, 2),
              ("Telephone Charges", 100, 300, 1), ("Thermometer", 150, 250, 1)],
    "list2": [("Admission Kit", 300, 900, 1), ("Housekeeping Charges", 200, 600, 1)],
    "list3": [("Cotton and Gauze", 100, 500, 2), ("Surgical Blades", 60, 150, 4)],
    "list4": [("Registration Charges", 200, 700, 1), ("Infusion Pump Charges", 400, 900, 2)],
}
UNSEEN = {
    "professional": [("Dr. visit - ortho", 700, 1500, 4), ("Assistant Surgeon Charges", 4000, 9000, 1),
                     ("RMO Round Charges", 300, 600, 4), ("Physiotherapist Session", 500, 900, 3)],
    "procedure": [("O.T. Rent (Major)", 8000, 22000, 1), ("Minor Procedure Room", 1500, 4000, 1),
                  ("Suturing Charges", 800, 2500, 1)],
    "diagnostics": [("Serum Creatinine", 200, 400, 2), ("CECT Abdomen", 4500, 8000, 1),
                    ("2D Echo Doppler", 1500, 3000, 1), ("Haemogram", 250, 500, 2)],
    "medicine": [("Inj. Pantop 40", 50, 120, 8), ("NS 500ml", 40, 90, 10), ("Drugs & Disposables", 2500, 9000, 1),
                 ("Tab. Augmentin 625", 18, 32, 14)],
    "implant": [("DHS Plate with Screws", 9000, 30000, 1), ("Drug Eluting Stent", 28000, 38000, 1)],
    "ambulance": [("Ambulance pick-up", 1200, 3200, 1)],
    "nursing": [("Nursing Care per day", 300, 800, 1)],
    "list1": [("Gloves Exam (pair)", 15, 40, 20), ("Pt Attender Food", 200, 500, 3),
              ("N95 Mask", 60, 120, 4), ("Adult Diapers", 45, 80, 8)],
    "list2": [("Welcome / Admission Kit", 300, 800, 1), ("Room Cleaning Charge", 200, 500, 1)],
    "list3": [("Gauze swab 10x10", 10, 30, 10), ("Bard Parker Blade No. 15", 20, 60, 4)],
    "list4": [("Regn. Fee", 100, 500, 1), ("Urine Container", 20, 60, 2)],
}
PROBLEMS = ["duplicate", "bad_multiplication", "mystery_item", "cosmetic", "supplement", "waiting_period",
            "first_30_days", "total_mismatch", "two_room_rates", "scanned"]
DIAGNOSES = ["Dengue fever", "Acute appendicitis", "Fracture of left tibia", "Community acquired pneumonia",
             "Acute gastroenteritis"]


def money(rupees):
    head, tail = str(rupees)[:-3], str(rupees)[-3:]
    groups = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return ",".join([*groups, tail])


def expected_payable(bill):
    """The answer worked out a second way, in fractions of a rupee and without importing the engine.

    Only used for bills with no planned problem. Uses the true category of each line.
    """
    from fractions import Fraction as F
    insured = F(bill["sum_insured"])
    room_limit, icu_limit = min(insured * F(2, 100), 5000), min(insured * F(5, 100), 10000)
    by = {}
    for line in bill["lines"]:
        by.setdefault(line["category"], []).append(line)
    amount = lambda *names: sum((F(x["amount"]) for n in names for x in by.get(n, [])), F(0))  # noqa: E731
    room = by["room"][0]
    room_part = min(amount("room", "nursing", "list2"), room_limit * room["qty"])
    icu_part = min(amount("icu"), icu_limit * sum(x["qty"] for x in by.get("icu", [])))
    ratio = min(F(1), F(room_limit) / room["rate"])
    linked = amount("professional", "procedure", "list3", "list4") * ratio
    total = room_part + icu_part + linked + amount("diagnostics", "medicine", "implant") + min(amount("ambulance"), F(2000))
    if "cataract" in bill["diagnosis"].lower():
        total = min(total, insured / 4, F(40000))
    return float(round(min(total, F(bill["balance"])) * F(95, 100), 2))


def build(rng, index, catalogue, problem, tag):
    stay = rng.randint(2, 6)
    admitted = date(2026, rng.randint(1, 11), rng.randint(1, 28))
    insured = rng.choice([100000, 200000, 300000, 500000])
    limit = min(insured * 2 // 100, 5000)
    over_limit = rng.random() < 0.45 or problem == "two_room_rates"
    rate = rng.randrange(limit + 500, limit * 2 + 500, 100) if over_limit else rng.randrange(limit // 2, limit + 1, 100)
    bill = {"bill_no": f"{tag}-{index:03d}", "patient": f"Test Patient {index:02d}", "admitted": admitted.isoformat(),
            "discharged": (admitted + timedelta(days=stay)).isoformat(), "diagnosis": rng.choice(DIAGNOSES),
            "sum_insured": insured, "balance": rng.choice([insured, insured, insured // 2, 40000]),
            "policy_start": (admitted - timedelta(days=rng.randint(800, 1500))).isoformat(),
            "problem": problem, "lines": []}

    def add(category, text, qty, unit, amount=None, planned=False):
        bill["lines"].append({"description": text, "category": category, "qty": qty, "rate": unit,
                              "amount": amount if amount is not None else qty * unit, "planned_review": planned})

    add("room", rng.choice(["Room Rent - Private", "Semi Private Ward", "Bed Charges - General Ward"]), stay, rate)
    if problem == "two_room_rates":
        add("room", "Room Rent - Deluxe Room", 1, rate + 1500)
    # ICU only when the room is within its limit; otherwise the bill is truly ambiguous.
    if not over_limit and rng.random() < 0.3:
        add("icu", "ICU Charges", rng.randint(1, 3), rng.randrange(4000, 14000, 500))
    categories = ["professional", "medicine", "diagnostics", *rng.sample(
        ["professional", "procedure", "medicine", "diagnostics", "implant", "ambulance", "nursing", "list1", "list1",
         "list2", "list3", "list4"], rng.randint(4, 8))]
    used = set()
    for category in categories:
        text, low, high, most = rng.choice(catalogue[category])
        if text not in used:
            used.add(text)
            add(category, text, rng.randint(1, most), rng.randint(low, high))
    if problem == "two_room_rates":
        for line in bill["lines"]:
            line["planned_review"] = line["category"] in ("professional", "procedure", "list3", "list4")
    if problem == "duplicate":
        copy = next(x for x in bill["lines"] if x["category"] == "diagnostics")
        bill["lines"].append({**copy, "planned_review": True})
    if problem == "bad_multiplication":
        add("medicine", "Syrup Paracetamol", 3, 120, 460, True)
    if problem == "mystery_item":
        add("unknown", rng.choice(["Misc. Charges", "Package Difference", "Service Fee B"]), 1, 2500, planned=True)
    if problem == "cosmetic":
        add("cosmetic", "Cosmetic Scar Revision", 1, 15000, planned=True)
    if problem == "supplement":
        add("supplement", "Protein Powder 400g", 1, 850, planned=True)
    if problem == "waiting_period":
        bill["diagnosis"] = "Inguinal hernia"
        bill["policy_start"] = (admitted - timedelta(days=300)).isoformat()
    if problem == "first_30_days":
        bill["policy_start"] = (admitted - timedelta(days=12)).isoformat()
    total = sum(x["amount"] for x in bill["lines"])
    bill["printed_total"] = total + (1000 if problem == "total_mismatch" else 0)
    bill["expected_payable"] = expected_payable(bill) if problem is None else None
    return bill


def draw(bill, path, layout):
    styles = getSampleStyleSheet()
    shown = lambda iso: date.fromisoformat(iso).strftime("%d-%m-%Y")  # noqa: E731
    if layout == "plain":
        return draw_plain(bill, path, shown)
    if bill["problem"] == "scanned":
        return draw_scan(bill, path)
    head = [f"Bill No: {bill['bill_no']}", f"Patient Name: {bill['patient']}", f"Admitted: {shown(bill['admitted'])}",
            f"Discharged: {shown(bill['discharged'])}", f"Diagnosis: {bill['diagnosis']}"]
    story = [Paragraph("Sample Care Hospital", styles["Title"]), Paragraph(NOTE, styles["Italic"]), Spacer(1, 10)]
    story += [Paragraph(text, styles["Normal"]) for text in head] + [Spacer(1, 12)]
    if layout == "ruled":
        rows = [["S.No", "Particulars", "Qty", "Rate", "Amount"]]
        rows += [[i, Paragraph(x["description"], styles["Normal"]), x["qty"], money(x["rate"]), money(x["amount"])]
                 for i, x in enumerate(bill["lines"], 1)]
        rows.append(["", "Grand Total", "", "", money(bill["printed_total"])])
        widths = [35, 235, 45, 80, 90]
    else:  # grouped: other column order, section headings, subtotals, "Rs." amounts
        rows = [["Service", "Unit Price", "Units", "Net Amount (Rs.)"]]
        groups = {"STAY": ("room", "icu", "nursing", "list2"), "PHARMACY": ("medicine", "implant", "list1", "list3", "supplement")}
        placed = [x for names in groups.values() for x in bill["lines"] if x["category"] in names]
        groups["SERVICES"] = tuple({x["category"] for x in bill["lines"] if not any(x is y for y in placed)})
        for title, names in groups.items():
            members = [x for x in bill["lines"] if x["category"] in names]
            if members:
                rows.append([title, "", "", ""])
                rows += [[x["description"], f"Rs. {money(x['rate'])}.00", x["qty"], f"Rs. {money(x['amount'])}.00"]
                         for x in members]
                rows.append(["Sub Total", "", "", f"Rs. {money(sum(x['amount'] for x in members))}.00"])
        rows.append(["Total Bill", "", "", f"Rs. {money(bill['printed_total'])}.00"])
        widths = [230, 90, 50, 115]
    table = Table(rows, colWidths=widths, repeatRows=1)
    table.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.grey), ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey)]))
    SimpleDocTemplate(str(path), pagesize=A4, title=f"Synthetic bill {bill['bill_no']}").build([*story, table])


def draw_plain(bill, path, shown):
    """No ruled lines; long names wrap onto a second row."""
    pdf = Canvas(str(path), pagesize=A4)
    pdf.setFont("Helvetica-Bold", 14)
    pdf.drawString(50, 790, "Demo City Nursing Home")
    pdf.setFont("Helvetica", 9)
    pdf.drawString(50, 776, NOTE)
    for y, text in ((752, f"Patient: {bill['patient']}"), (738, f"Bill No: {bill['bill_no']}"),
                    (724, f"DOA: {shown(bill['admitted'])}"), (710, f"DOD: {shown(bill['discharged'])}"),
                    (696, f"Diagnosis: {bill['diagnosis']}")):
        pdf.drawString(50, y, text)
    y = 668
    def row(name, qty, rate, amount):
        pdf.drawString(50, y, name)
        for x, value in ((330, qty), (420, rate), (520, amount)):
            pdf.drawRightString(x, y, str(value))
    row("Description", "Qty", "Rate", "Amount")
    for line in bill["lines"]:
        y -= 18
        words, first = line["description"].split(), line["description"]
        rest = ""
        if len(first) > 22:
            half = len(words) // 2 or 1
            first, rest = " ".join(words[:half]), " ".join(words[half:])
        row(first, line["qty"], money(line["rate"]), money(line["amount"]))
        if rest:
            y -= 11
            pdf.drawString(50, y, rest)
    y -= 24
    row("Grand Total", "", "", money(bill["printed_total"]))
    pdf.save()


def draw_scan(bill, path):
    """A page that is only a picture, like a phone photo of a bill."""
    from io import BytesIO

    from PIL import Image, ImageDraw
    from reportlab.lib.utils import ImageReader
    image = Image.new("RGB", (900, 1200), "white")
    pen = ImageDraw.Draw(image)
    pen.text((60, 60), NOTE, fill="black")
    for i, line in enumerate(bill["lines"]):
        pen.text((60, 120 + 24 * i), f"{line['description']}   {line['amount']}", fill="black")
    data = BytesIO()
    image.save(data, "PNG")
    data.seek(0)
    pdf = Canvas(str(path), pagesize=A4)
    pdf.drawImage(ImageReader(data), 30, 60, 535, 720)
    pdf.save()


def main():
    shutil.rmtree(OUT, ignore_errors=True)
    for name, count, seed, catalogue in (("standard", 40, 11, STANDARD), ("unseen", 40, 29, UNSEEN)):
        folder = OUT / name
        folder.mkdir(parents=True)
        rng = random.Random(seed)
        # Half the bills are clean. The other half take turns through the ten problems.
        problems = [None if i % 2 == 0 else PROBLEMS[(i // 2) % 10] for i in range(count)]
        for i, problem in enumerate(problems, 1):
            bill = build(rng, i, catalogue, problem, name[:3].upper())
            layout = "ruled" if problem == "scanned" else ("ruled", "grouped", "plain")[i % 3]
            bill["layout"] = layout
            draw(bill, folder / f"{bill['bill_no']}.pdf", layout)
            (folder / f"{bill['bill_no']}.json").write_text(json.dumps(bill, indent=1))
        print(name, count, "bills")


if __name__ == "__main__":
    main()
