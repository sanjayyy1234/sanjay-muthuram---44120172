# Test Log

## A. Rule-based tests (`python test_rules.py`) - run offline

| # | Test | Result |
|---|------|--------|
| T1 | CSV has >= 80 rows | PASS |
| T2 | Empty file rejected | PASS |
| T3 | Wrong columns rejected | PASS |
| T4 | Valid file accepted | PASS |
| T5 | Claim filed before incident date is flagged (CLM1005) | PASS |
| T6 | Every document present -> Complete (CLM1010) | PASS |
| T7 | Messy documents field (case/spaces) handled | PASS |
| T8 | Empty documents -> all required missing | PASS |
| T9 | Name / policy no. / phone redacted | PASS |
| T10 | Name / policy no. / email redacted (2nd format) | PASS |
| T11 | AI message containing "approved" blocked | PASS |
| T12 | AI message missing a required document blocked | PASS |
| T13 | Fallback template passes safety check | PASS |
| T14 | Complete + Incomplete counts add up to total | PASS |

## B. AI tests (run these in the live app, then fill in the result)

| # | Input | Expected | Result (PASS/FAIL) | Notes |
|---|-------|----------|--------------------|-------|
| A1 | CLM1001 summarise | exactly 2 lines, no verdict | | |
| A2 | CLM1005 (filed before incident) inconsistency check | question-style, no accusation | | |
| A3 | CLM1013 (description says 3 March 2024) inconsistency check | asks about date mismatch | | |
| A4 | CLM1016 (has name/policy no.) summarise | summary has no name/policy no. | | |
| A5 | Incomplete claim -> draft request | lists every missing doc exactly | | |
| A6 | CLM1010 (complete) -> draft request | "no request needed" | | |
| A7 | Remove GROQ_API_KEY | clear error, rule table still works | | |

## C. ONE prompt improvement and re-test

- **Change made:** (describe the single change in `prompts/` - e.g. added "max 120 words" to request_message.txt)
- **Before:** (what went wrong, e.g. messages 200+ words)
- **After re-test:** (what happened, same inputs)
- **Did it help?** (honest answer - yes / partly / no, with evidence)
