# Where the data comes from

**Policy rules** (`policy.json`): ICICI Lombard's published Arogya Sanjeevani wording and IRDAI circular 151/06/2020, linked in the README.

**Bills** (`bills/`): synthetic, made by `tools/make_bills.py`. No real hospital or patient.

**Wordings** (`wordings.csv`): names only, no prices. Built by `tools/make_wordings.py`.

| Source | Used for | Copy read |
|---|---|---|
| CGHS 2025 rate list (Government of India) | tests, procedures, consultations | github.com/gsparsh17/HIMS_Api, `data/cghs-2025-rate-items.csv` |
| CGHS 2025 implant list | implants | github.com/yahiyabinhadi7-del/CGHS-RATES, `cghs-rates.json` |
| IRDAI Annexure A, Lists I to IV | not-covered and bundled items | github.com/dakshbillcut/bima-sahayak, `data/reference/irdai_non_payable_items.csv` |
| Indian Medicine Dataset (MIT licence, junioralive) | 1,500 medicine names, picked at random | github.com/junioralive/Indian-Medicine-Dataset |

The first three were read from other people's copies of the official lists, not checked line by line against the originals. The three repositories had no licence file when read on 27 Dec 2026.

**Language model**: sentence-transformers/all-MiniLM-L6-v2 (Apache 2.0), ONNX copy hosted by Chroma. Downloaded on first use.
