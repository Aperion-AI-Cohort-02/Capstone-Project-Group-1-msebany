# Evaluation

Results of PriorAuth Intelligence on the synthetic dataset (`data/cases`, 15 dev / 25 test
cases). Report files are in `reports/`. The full report (every metric from the guide's chapter 15
and the one-time test-split run) is added by task P-52. This file starts with the scanned-page
analysis from P-53.

## Scanned pages: route misses on the dev split (P-53, GAP-27)

**Baseline:** `reports/e2e_dev_rules.json` (rules-only intake, dev split). Route accuracy is
**0.80** (12 of 15). The guide's older figure of 0.733 included case_002, which was fixed by the
NPI re-read without blur (PR #30). All three remaining misses come from scanned PDF pages. Every
other document in those cases (clean PDFs, DOCX and the insurance card photos) reads correctly.

### Why each case misses

The OCR text from `documents/` was compared line by line with the clean copy in `clean/`.

| Case | Route gold → got | Criterion wrong | Fact that is wrong (scanned file) | What OCR read | Clean text |
|---|---|---|---|---|---|
| case_019 | expedited → request_documents | C2 met → not_met; C3 met → unknown | referral_order.pdf: `ordering_provider_npi`, `order_date`, plus member ID, name, DOB and plan not found; provider name "Maty Williams" | `NPI: 201618639` (first digit lost); `of order: "11/05/2026 t .` (label lost); `Patient: Deborah`; `Date of birth: 964,` | `NPI: 5201618639`; `Date of order: 11/05/2026`; `Patient: Deborah Myers`; `Date of birth: 04/04/1964` |
| case_036 | standard → request_documents | C6 met → unknown | clinical_note.pdf: `prior_lumbar_mri_date`, `therapy_end_date` (also `symptoms_persist`, `red_flags`) | `MRI lumbar spine on 04/1772025.`; `09/05/2026 to 19/22/2026`; `Symptoms despite consegvative care`; `Red flags: non�dentified.` | `04/17/2025`; `10/22/2026`; `Symptoms persist despite conservative care`; `Red flags: none identified.` |
| case_037 | standard → request_documents | C2 met → not_met | referral_order.pdf: `ordering_provider_name`, `ordering_provider_npi` (also `planned_service_date`; plan name "CRHP. Medicare Advantage") | `7 # provider: By Reeves, DO NPI: hak +`; `Requested date of service 4 12/16/2026` | `Ordering provider: Amy Reeves, DO NPI: 3944343888`; `Requested date of service: 12/16/2026` |

How the wrong facts change the route:

- **case_019:** C2 needs a valid NPI and an order date (C2.2, C2.4), so it is not met. C3 needs
  the order date to check that the clinical note is recent (C3.3), so it is unknown. Either one
  is enough for `request_documents`.
- **case_036:** without the prior MRI date, the rules cannot rule out an MRI within 12 months
  (C6.1), so C6 is unknown. The therapy end date and the "symptoms persist" line are also lost,
  but C4 still comes out met, because the therapy record (a clean PDF) supplies the therapy dates.
- **case_037:** the label "Ordering provider:" and the NPI digits are destroyed by speckle on
  one line, so C2.2 fails.

In all three cases the route falls back to `request_documents`, which is the safe direction. A
reviewer is asked for a readable copy; no case is wrongly approved or wrongly marked not
eligible.

### What was tried

Each setting was tried in `intake/text.py` (preprocessing before Tesseract), run through
`priorauth.evaluation.intake_eval --split dev --no-llm`, and compared with the current setting.
Only the dev split was used. The OCR cache was keyed by setting, so no run reused another's
text.

| Setting (DPI, denoise, despeckle) | Fact accuracy | Citation accuracy | Route accuracy | Criterion agreement | Intake time (15 cases) |
|---|---|---|---|---|---|
| **300, median 3×3, no (current)** | **0.9517** | **0.9959** | **0.800** | 0.9619 | 33 s |
| 400, median 3×3, no | 0.9517 | 0.9959 | 0.800 | 0.9714 | 29 s |
| 400, none, no | 0.9479 | 0.9939 | 0.733 | 0.9524 | 31 s |
| 400, non-local means, no | 0.9498 | 0.9939 | 0.800 | 0.9714 | 105 s |
| 400, non-local means, yes | 0.9517 | 0.9939 | 0.733 | 0.9524 | 107 s |
| 400, none, yes | 0.9479 | 0.9939 | 0.733 | 0.9524 | 29 s |
| 300, non-local means, yes | 0.9479 | 0.9959 | 0.733 | 0.9524 | 74 s |

Two other options were also checked first: Tesseract page mode 6 (one text block) instead of 4,
and dropping the word-confidence cut-off (40). They were compared by how many lines of the four
scanned dev pages matched the clean text exactly. Page mode 6 was never among the best
settings, and dropping the cut-off always scored lower than keeping it, so neither was run
through the full evaluation.

No setting was kept. The two closest candidates trade errors instead of removing them:

- **400 DPI + median:** fixes 8 facts but breaks 8 others. It recovers case_019's DOB, NPI and
  order date, but loses the CPT and ICD-10 codes on case_036 and case_037, and the member ID on
  case_002. The route stays 12 of 15.
- **400 DPI + non-local means:** fixes 8 facts but breaks 9. case_019 becomes correct
  (expedited), but case_002 loses its NPI and falls to `request_documents`, so the route stays
  12 of 15. It is also three times slower.

The noise in these synthetic faxes is random per page, so a setting that clears one line damages
another. This is the same reason the NPI line is already re-read without blur only when its check
digit fails (`intake/tool.py`), rather than for every page.

### Conclusion

Route accuracy on dev stays at **0.80**. The three misses are explained above: OCR on heavily
speckled synthetic faxes loses key characters, and the system routes such cases to
`request_documents` instead of guessing. No change to `intake/text.py` was kept.

A possible next step, not done here: re-read a page at 400 DPI only when a required field fails
a check. Examples are an order date missing on a referral, or a date that does not parse. This
would extend the existing NPI check-digit retry to other fields that can be checked. It should be
measured on dev before being kept, like the settings above.
