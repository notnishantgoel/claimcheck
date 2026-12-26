"""Read a hospital bill PDF into a header and a list of lines."""
import re
from dataclasses import dataclass, field
from datetime import date, datetime

import pdfplumber

COLUMNS = {
    "description": ["particulars", "description", "service", "item"],
    "qty": ["qty", "days/qty", "units", "nos"],
    "rate": ["rate", "unit price", "price"],
    "amount": ["amount", "total", "net amount"],
}
HEADER_FIELDS = {
    "bill_no": r"Bill No\.?\s*:\s*(\S+)",
    "patient": r"Patient(?: Name)?\s*:\s*(.+?)(?=\s{2,}|\s+(?:Bill No|Admi|Disch|Diag)|$)",
    "admitted": r"(?:Admitted|Admission Date|DOA)\s*:\s*(\d{2}[-/]\d{2}[-/]\d{4})",
    "discharged": r"(?:Discharged|Discharge Date|DOD)\s*:\s*(\d{2}[-/]\d{2}[-/]\d{4})",
    "diagnosis": r"Diagnosis\s*:\s*(.+?)(?=\s{2,}|$)",
}


@dataclass
class Line:
    number: int
    description: str
    qty: int
    rate: int
    amount: int  # all money is whole paise
    page: int = 1


@dataclass
class Bill:
    bill_no: str = ""
    patient: str = ""
    admitted: date | None = None
    discharged: date | None = None
    diagnosis: str = ""
    lines: list[Line] = field(default_factory=list)
    printed_total: int | None = None
    problems: list[str] = field(default_factory=list)


def to_paise(text):
    """'Rs. 1,20,000.50' -> 12000050. None if it is not a number."""
    cleaned = re.sub(r"(?i)rs\.?|₹|inr|,|\s", "", text or "")
    if not re.fullmatch(r"-?\d+(\.\d{1,2})?", cleaned):
        return None
    rupees, _, paise = cleaned.partition(".")
    value = abs(int(rupees)) * 100 + int(paise.ljust(2, "0") or 0)
    return -value if cleaned.startswith("-") else value


def _column_map(cells):
    names = {}
    for index, cell in enumerate(cells):
        label = re.sub(r"\s*\(.*\)", "", (cell or "").strip().lower())
        for name, options in COLUMNS.items():
            if label in options:
                names.setdefault(name, index)
    return names if {"description", "amount"} <= names.keys() else None


def _rows_from_words(page):
    """For bills with no ruled table: split each text row where there is a wide gap."""
    rows = []
    for line in page.extract_text_lines(return_chars=True):
        cells, last = [""], None
        for char in line["chars"]:
            if last and char["x0"] - last["x1"] > 9:
                cells.append("")
            elif last and char["x0"] - last["x1"] > 1.2 and not cells[-1].endswith(" "):
                cells[-1] += " "
            cells[-1] += char["text"]
            last = char
        rows.append([cell.strip() for cell in cells])
    return rows


def read_bill(path):
    bill = Bill()
    with pdfplumber.open(path) as pdf:
        text = "\n".join(page.extract_text() or "" for page in pdf.pages)
        if len(text.strip()) < 40:
            bill.problems.append("This PDF has no readable text. It looks like a scan, so a person must enter it.")
            return bill
        for name, pattern in HEADER_FIELDS.items():
            match = re.search(pattern, text, re.M)
            if match:
                value = match.group(1).strip()
                if name in ("admitted", "discharged"):
                    value = datetime.strptime(value.replace("/", "-"), "%d-%m-%Y").date()
                setattr(bill, name, value)
        columns = None
        for page_number, page in enumerate(pdf.pages, 1):
            tables = page.extract_tables()
            rows = [row for table in tables for row in table] if tables else _rows_from_words(page)
            for row in rows:
                header = _column_map(row)
                if header:
                    columns = header
                    continue
                if columns:
                    _read_row(bill, row, columns, page_number)
    if not bill.lines:
        bill.problems.append("No bill lines were found.")
    if bill.admitted is None or bill.discharged is None:
        bill.problems.append("The admission or discharge date is missing.")
    if bill.printed_total is None:
        bill.problems.append("The bill has no printed total to check against.")
    elif bill.lines and sum(line.amount for line in bill.lines) != bill.printed_total:
        bill.problems.append("The lines do not add up to the printed total.")
    return bill


def _read_row(bill, row, columns, page_number):
    cells = [re.sub(r"\s+", " ", cell or "").strip() for cell in row]
    joined = " ".join(cell for cell in cells if cell)
    if re.match(r"(?i)(grand total|total bill|bill total)", joined):
        numbers = [to_paise(cell) for cell in cells if to_paise(cell) is not None]
        if numbers:
            bill.printed_total = numbers[-1]
        return
    if not joined or re.match(r"(?i)sub-?\s?total", joined):
        return
    if len(cells) <= columns["amount"]:
        # A wrapped description continues on its own row in bills without ruled lines.
        filled = [cell for cell in cells if cell]
        if len(filled) == 1 and bill.lines and bill.printed_total is None and to_paise(filled[0]) is None:
            bill.lines[-1].description += " " + filled[0]
        return
    amount = to_paise(cells[columns["amount"]])
    description = cells[columns["description"]]
    if amount is None or not description:
        return  # section heading
    qty_text = cells[columns["qty"]] if "qty" in columns else "1"
    rate = to_paise(cells[columns["rate"]]) if "rate" in columns else amount
    qty = int(float(qty_text)) if re.fullmatch(r"\d+(\.0+)?", qty_text) else 1
    bill.lines.append(Line(len(bill.lines) + 1, description, qty, rate if rate is not None else amount,
                           amount, page_number))
