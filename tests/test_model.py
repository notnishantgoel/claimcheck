"""Safety rules for what the model may settle by itself."""
from claimcheck.model import decide, read, threshold


def test_model_settles_clear_new_wording():
    assert read(["Serum Creatinine", "Inj. Pantop 40"])[0][0] == "diagnostics"
    assert 0.9 < threshold() < 1


def test_model_can_never_refuse_payment_alone():
    assert decide("Zzz", ("list1", 0.999), 0.95)[0] == "unknown"


def test_rule_and_model_disagreement_goes_to_a_person():
    assert decide("Surgeon Fee", ("diagnostics", 0.9), 0.95)[0] == "unknown"


def test_unsure_model_goes_to_a_person():
    assert decide("Zzz", ("medicine", 0.80), 0.95)[0] == "unknown"
