"""Cases worked out by hand. The sums are in the comments so anyone can check them."""
from datetime import date

import pytest

from claimcheck.engine import Cover, check, rupees
from claimcheck.reader import Bill, Line, to_paise

COVER = Cover(200_000_00, 200_000_00, date(2022, 1, 1))  # room limit: 2% of 2,00,000 = 4,000 a day


def bill(*items, diagnosis="Dengue fever"):
    lines = [Line(i, name, qty, rate * 100, qty * rate * 100) for i, (name, qty, rate) in enumerate(items, 1)]
    return Bill("T1", "Test", date(2026, 5, 1), date(2026, 5, 4), diagnosis, lines, sum(x.amount for x in lines))


def status(result):
    return [v.status for v in result.verdicts]


def test_room_over_limit_cuts_linked_charges_but_not_medicine():
    result = check(bill(("Room Rent", 3, 8000), ("Surgeon Fee", 1, 20000), ("Pharmacy Charges", 1, 5000)), COVER)
    # room 3 x 4,000 = 12,000; surgeon 20,000 x 4,000/8,000 = 10,000; medicine 5,000 in full
    assert [v.allowed for v in result.verdicts] == [12000_00, 10000_00, 5000_00]
    assert result.payable == 25650_00  # 27,000 less 5%
    assert result.state == "decided"


def test_room_exactly_at_limit_is_not_cut():
    result = check(bill(("Room Rent", 2, 4000), ("Surgeon Fee", 1, 10000)), COVER)
    assert status(result) == ["pay", "pay"]


def test_nursing_shares_the_room_limit():
    result = check(bill(("Room Rent", 2, 3800), ("Nursing Charges", 2, 500)), COVER)
    assert [v.allowed for v in result.verdicts] == [7600_00, 400_00]  # 8,000 in total


def test_icu_limit_and_no_proportionate_cut_from_icu():
    result = check(bill(("ICU Charges", 2, 12000), ("Surgeon Fee", 1, 10000)), COVER)
    assert [v.allowed for v in result.verdicts] == [20000_00, 10000_00]


def test_different_room_rates_go_to_a_person():
    result = check(bill(("Room Rent", 2, 6000), ("Room Rent Deluxe Room", 1, 9000), ("Surgeon Fee", 1, 10000)), COVER)
    assert status(result)[2] == "review"


def test_not_covered_items_and_ambulance_limit():
    result = check(bill(("Surgical Gloves", 10, 50), ("Ambulance Charges", 1, 3000)), COVER)
    assert [v.allowed for v in result.verdicts] == [0, 2000_00]


def test_unknown_item_is_held_and_never_counted():
    result = check(bill(("Pharmacy Charges", 1, 1000), ("Misc. Charges", 1, 2000)), COVER)
    assert result.state == "needs_review"
    assert (result.payable, result.payable_if_all_held_lines_pass) == (950_00, 2850_00)


def test_reviewer_can_settle_a_held_line():
    b = bill(("Pharmacy Charges", 1, 1000), ("Misc. Charges", 1, 2000))
    assert check(b, COVER, {2: {"action": "treat_as", "value": "medicine"}}).payable == 2850_00
    assert check(b, COVER, {2: {"action": "reject"}}).payable == 950_00
    assert check(b, COVER, {2: {"action": "amount", "value": 1000_00}}).payable == 1900_00
    with pytest.raises(ValueError):
        check(b, COVER, {2: {"action": "amount", "value": 9999_00}})


def test_duplicate_and_bad_multiplication_are_held():
    b = bill(("ECG", 1, 400), ("ECG", 1, 400), ("X-Ray", 2, 500))
    b.lines[2].amount = 1500_00
    assert status(check(b, COVER)) == ["pay", "review", "review"]


def test_waiting_period_stops_the_claim_until_a_person_decides():
    young = Cover(200_000_00, 200_000_00, date(2025, 5, 2))  # one day short of 12 months
    b = bill(("Pharmacy Charges", 1, 1000), diagnosis="Cataract surgery")
    result = check(b, young)
    assert (result.state, result.payable) == ("needs_review", 0)
    assert "11 months" in result.claim_holds[0]["reason"]
    assert check(b, young, claim_decisions={"specified_wait": "waive"}).payable == 950_00
    assert check(b, young, claim_decisions={"specified_wait": "uphold"}).state == "rejected"


def test_cataract_limit_then_copay():
    result = check(bill(("Surgeon Fee", 1, 60000), diagnosis="Cataract surgery"), COVER)
    assert result.payable == 38000_00  # limit is 40,000; less 5%


def test_remaining_cover_is_applied_before_copay():
    low = Cover(200_000_00, 10_000_00, date(2022, 1, 1))
    assert check(bill(("Pharmacy Charges", 1, 30000)), low).payable == 9500_00


def test_money():
    assert to_paise("Rs. 1,20,000.50") == 12000050
    assert to_paise("abc") is None
    assert rupees(12000050) == "Rs. 1,20,000.50"
