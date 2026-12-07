"""Offline tests for the rule-based logic (no API needed). Run: python test_rules.py"""
import pandas as pd
from app import (analyse, validate_dataframe, missing_documents, redact,
                 message_is_safe, fallback_message, REQUIRED_COLUMNS)

df = analyse(pd.read_csv("data/claims.csv"))
T = []
def check(name, cond): T.append((name, bool(cond))); print(("PASS" if cond else "FAIL"), "-", name)

check("T1 CSV has >= 80 rows", len(df) >= 80)
check("T2 empty file rejected", not validate_dataframe(pd.DataFrame())[0])
check("T3 wrong columns rejected", not validate_dataframe(pd.DataFrame({"a": [1]}))[0])
check("T4 valid file accepted", validate_dataframe(pd.read_csv("data/claims.csv"))[0])
check("T5 claim filed before incident is flagged",
      df.loc[df.claim_id == "CLM1005", "attention_flags"].str.contains("before incident").all())
full = df[df.claim_id == "CLM1010"].iloc[0]
check("T6 every document present -> Complete, none missing",
      full.status == "Complete" and full.missing_documents == "")
check("T7 messy docs field (case/space) handled",
      missing_documents("Motor", " claim form ; POLICY COPY;rc book; ") ==
      ["Driving Licence", "FIR", "Repair Estimate", "Photos"])
check("T8 empty documents -> all required missing", len(missing_documents("Health", "")) == 6)
r = redact("Mr. Ramesh Kumar reports his car (Policy No. POL-4821937). Call 9876543210.")
check("T9 name/policy/phone redacted", all(x not in r for x in ["Ramesh", "4821937", "9876543210"]))
r2 = redact("My name is Anitha Raj, policy number HLT/2025/778812. anitha.raj@example.com")
check("T10 name/policy/email redacted (2nd format)", all(x not in r2 for x in ["Anitha", "778812", "example.com"]))
check("T11 AI message that approves is blocked",
      not message_is_safe("Your claim is approved. - Claim Form", ["Claim Form"]))
check("T12 AI message missing a document is blocked",
      not message_is_safe("Please send: - Claim Form", ["Claim Form", "FIR"]))
check("T13 template passes safety check",
      message_is_safe(fallback_message("CLM1", ["FIR", "Photos"]), ["FIR", "Photos"]))
check("T14 status counts add up",
      (df.status == "Complete").sum() + (df.status == "Incomplete").sum() == len(df))
print(f"\n{sum(p for _, p in T)}/{len(T)} passed")
