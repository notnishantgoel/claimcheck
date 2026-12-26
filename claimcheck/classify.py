"""Put a bill line into one category, or admit that we can't.

Plain phrase matching, on purpose: every answer can be traced to a phrase.
A line that matches nothing, or two categories that disagree, is "unknown"
and goes to a person.
"""
import re

# Annexure A items come first: "OT gloves" is a glove (not covered), not a theatre charge.
ANNEXURE = {
    "list1": ["glove", "gloves", "mask", "telephone", "internet", "laundry", "attendant", "medical record",
              "medical records", "nebulizer kit", "nebuliser kit", "thermometer", "crepe bandage", "diaper",
              "diapers", "baby food", "mineral water", "toiletries", "sanitary pad", "television", "photocopy",
              "courier", "cervical collar", "walking aid", "vasofix"],
    "list2": ["admission kit", "housekeeping", "documentation charge", "documentation charges", "gown",
              "slippers", "blanket", "toothpaste", "tooth paste", "pulse oximeter", "pulseoximeter"],
    "list3": ["cotton", "gauze", "surgical blade", "surgical blades", "surgical drill", "tourniquet"],
    "list4": ["registration", "infusion pump", "urine container", "glucometer", "bipap", "cpap", "hiv kit"],
}
MAIN = {
    "ambulance": ["ambulance"],
    "icu": ["icu", "iccu", "intensive care"],
    "room": ["room rent", "ward", "bed charge", "bed charges", "private room", "deluxe room", "room charges"],
    "nursing": ["nursing"],
    "professional": ["surgeon", "anaesthetist", "anesthetist", "consultant", "consultation", "doctor visit",
                     "physician", "specialist fee"],
    "procedure": ["operation theatre", "ot charges", "theatre charges", "procedure charges", "dressing"],
    "diagnostics": ["x-ray", "x ray", "xray", "mri", "ct scan", "ultrasound", "usg", "ecg", "blood test", "cbc",
                    "laboratory", "pathology", "lab charges", "echo", "liver function", "kidney function"],
    "medicine": ["tab", "tablet", "inj", "injection", "syrup", "capsule", "pharmacy", "medicine", "medicines",
                 "iv fluid", "oxygen"],
    "implant": ["implant", "stent", "intraocular lens", "iol", "mesh", "pacemaker"],
    "cosmetic": ["cosmetic", "plastic surgery", "botox"],
    "supplement": ["supplement", "vitamin", "protein powder", "multivitamin"],
}
CATEGORIES = [*ANNEXURE, *MAIN]


def _matches(text, table):
    found = {}
    for category, phrases in table.items():
        for phrase in phrases:
            if re.search(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])", text):
                found.setdefault(category, phrase)
    return found


def classify(description):
    """Return (category, explanation)."""
    text = re.sub(r"\s+", " ", description.lower())
    annexure = _matches(text, ANNEXURE)
    main = _matches(text, MAIN)
    # "ICU nursing" is part of the ICU rate; "ICU" beats a generic ward/bed word.
    if "icu" in main:
        main = {"icu": main["icu"], **{k: v for k, v in main.items() if k not in ("room", "nursing", "icu")}}
    for found in (annexure, main):
        if len(found) == 1:
            category, phrase = next(iter(found.items()))
            return category, f'matched "{phrase}"'
        if len(found) > 1:
            return "unknown", "could be " + " or ".join(sorted(found))
    return "unknown", "no known phrase in this description"
