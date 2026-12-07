"""
Insurance Claim Completeness Checker  (AI-52)

* Completeness is decided ONLY by the rules table (DOC_RULES) + pandas.
* The LLM (Groq) only summarises, drafts polite requests and raises review questions.
* The app NEVER approves or rejects a claim - it reports and flags for a human.
"""
import io
import json
import os
import re
from pathlib import Path

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

load_dotenv()

# ----------------------------------------------------------------------------
# Config
# ----------------------------------------------------------------------------
MODEL_NAME = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
PROMPT_DIR = Path(__file__).parent / "prompts"
REQUIRED_COLUMNS = ["claim_id", "policy_type", "claim_amount", "incident_date",
                    "filed_date", "documents", "description"]
LATE_FILING_DAYS = 90  # rule-based "needs attention" threshold

# Rules table: required documents per policy type (source of truth)
DOC_RULES = {
    "Motor": ["Claim Form", "Policy Copy", "RC Book", "Driving Licence", "FIR",
              "Repair Estimate", "Photos"],
    "Health": ["Claim Form", "Hospital Bill", "Discharge Summary",
               "Doctor Prescription", "ID Proof", "Diagnostic Reports"],
    "Home": ["Claim Form", "Policy Copy", "Property Ownership Proof",
             "Damage Photos", "Repair Estimate", "ID Proof"],
}

# Words an AI message must never contain (human-in-the-loop boundary)
FORBIDDEN = re.compile(
    r"\b(approve[sd]?|approval|reject(?:ed|s|ion)?|den(?:y|ied|ies|ial)|"
    r"declin(?:e|ed)|will be paid|has been accepted|settled|fraud\w*)\b", re.I)


# ----------------------------------------------------------------------------
# Pure logic (pandas / rules) - no LLM involved
# ----------------------------------------------------------------------------
def validate_dataframe(df: pd.DataFrame):
    """Return (ok, message)."""
    if df is None or df.empty:
        return False, "The file is empty. Please upload a CSV with claim rows."
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        return False, ("Wrong file: missing required column(s): "
                       + ", ".join(missing)
                       + ". Expected columns: " + ", ".join(REQUIRED_COLUMNS))
    return True, ""


def parse_docs(value) -> list:
    if pd.isna(value):
        return []
    return [d.strip() for d in str(value).split(";") if d.strip()]


def missing_documents(policy_type, documents) -> list:
    """Compare submitted docs with the rules table (case/space-insensitive)."""
    key = str(policy_type).strip().title()
    required = DOC_RULES.get(key)
    if required is None:
        return []
    have = {d.lower() for d in parse_docs(documents)}
    return [d for d in required if d.lower() not in have]


def analyse(df: pd.DataFrame) -> pd.DataFrame:
    """Add status, missing docs and rule-based flags using pandas."""
    out = df.copy()
    out["policy_type"] = out["policy_type"].astype(str).str.strip().str.title()
    out["incident_dt"] = pd.to_datetime(out["incident_date"], errors="coerce")
    out["filed_dt"] = pd.to_datetime(out["filed_date"], errors="coerce")
    out["gap_days"] = (out["filed_dt"] - out["incident_dt"]).dt.days

    out["missing_list"] = [missing_documents(p, d)
                           for p, d in zip(out["policy_type"], out["documents"])]
    out["missing_documents"] = out["missing_list"].apply(lambda m: "; ".join(m))
    out["missing_count"] = out["missing_list"].apply(len)
    known = out["policy_type"].isin(DOC_RULES.keys())
    out["status"] = "Incomplete"
    out.loc[known & (out["missing_count"] == 0), "status"] = "Complete"
    out.loc[~known, "status"] = "Unknown policy type"

    def flags(r):
        f = []
        if pd.isna(r["incident_dt"]) or pd.isna(r["filed_dt"]):
            f.append("Invalid/missing date")
        else:
            if r["gap_days"] < 0:
                f.append("Filed before incident date")
            elif r["gap_days"] > LATE_FILING_DAYS:
                f.append(f"Filed {int(r['gap_days'])} days after incident")
        if r["policy_type"] not in DOC_RULES:
            f.append("Policy type not in rules table")
        if not str(r["description"]).strip() or str(r["description"]) == "nan":
            f.append("Empty description")
        return "; ".join(f)

    out["attention_flags"] = out.apply(flags, axis=1)
    out["needs_attention"] = out["attention_flags"] != ""
    return out


def redact(text) -> str:
    """Remove policy numbers, emails, phone numbers and names before API calls."""
    if text is None or (isinstance(text, float) and pd.isna(text)):
        return ""
    t = str(text)
    t = re.sub(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b", "[EMAIL]", t)
    t = re.sub(r"\b(?:\+91[\s-]?)?[6-9]\d{9}\b", "[PHONE]", t)
    t = re.sub(r"(?i)\b(?:policy|pol)\s*(?:no\.?|number|#)?\s*[:\-]?\s*[A-Z0-9][A-Z0-9/\-]{4,}",
               "[POLICY_NO]", t)
    t = re.sub(r"\b[A-Z]{2,5}[-/]\d[\w/\-]{3,}\b", "[POLICY_NO]", t)
    t = re.sub(r"\b[A-Z]{2,5}/\d{4}/\d+\b", "[POLICY_NO]", t)
    t = re.sub(r"(?i)\bmy name is\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})", "my name is [NAME]", t)
    t = re.sub(r"\b(?:Mr|Mrs|Ms|Miss|Dr|Shri|Smt)\.?\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2}",
               "[NAME]", t)
    return t


def load_prompt(name: str) -> str:
    return (PROMPT_DIR / f"{name}.txt").read_text(encoding="utf-8")


def fallback_message(claim_id, missing) -> str:
    bullets = "\n".join(f"- {m}" for m in missing)
    return (f"Dear Claimant,\n\nThank you for submitting claim {claim_id}. To help us "
            f"proceed with our review, could you please share the following "
            f"document(s)?\n\n{bullets}\n\nOur team will review the claim once the "
            f"documents are received.\n\nWarm regards,\nClaims Team")


def message_is_safe(text: str, missing: list) -> bool:
    """Reject AI output that decides the claim or omits a required document."""
    if not text or FORBIDDEN.search(text):
        return False
    low = text.lower()
    return all(m.lower() in low for m in missing)


# ----------------------------------------------------------------------------
# Groq API helpers
# ----------------------------------------------------------------------------
def get_api_key():
    try:
        key = st.secrets.get("GROQ_API_KEY")  # Streamlit Cloud / secrets.toml
    except Exception:
        key = None
    return key or os.getenv("GROQ_API_KEY")


def call_groq(prompt: str, temperature: float = 0.2, max_tokens: int = 300) -> str:
    """Returns text or raises RuntimeError with a user-friendly message."""
    key = get_api_key()
    if not key:
        raise RuntimeError("GROQ_API_KEY not found. Add it to .env or Streamlit secrets.")
    try:
        from groq import Groq
        client = Groq(api_key=key)
        resp = client.chat.completions.create(
            model=MODEL_NAME, temperature=temperature, max_tokens=max_tokens,
            messages=[{"role": "user", "content": prompt}])
        text = (resp.choices[0].message.content or "").strip()
    except Exception as e:  # network, auth, rate limit ...
        raise RuntimeError(f"Groq API error: {type(e).__name__} - {str(e)[:200]}")
    if not text:
        raise RuntimeError("The AI returned an empty response. Please try again.")
    return text


def ai_summary(row) -> str:
    prompt = load_prompt("summarise").format(
        policy_type=row["policy_type"], description=redact(row["description"]))
    text = call_groq(prompt, max_tokens=120)
    lines = [l.strip() for l in text.splitlines() if l.strip()][:2]
    return "\n".join(lines)


def ai_request_message(row):
    """Returns (message, used_fallback)."""
    missing = row["missing_list"]
    if not missing:
        return None, False
    prompt = load_prompt("request_message").format(
        claim_id=row["claim_id"], policy_type=row["policy_type"],
        missing_list="\n".join(f"- {m}" for m in missing))
    try:
        text = call_groq(prompt, temperature=0.3, max_tokens=350)
    except RuntimeError:
        raise
    if message_is_safe(text, missing):
        return text, False
    return fallback_message(row["claim_id"], missing), True


def ai_inconsistencies(row) -> list:
    gap = "" if pd.isna(row["gap_days"]) else int(row["gap_days"])
    prompt = load_prompt("inconsistency").format(
        policy_type=row["policy_type"], incident_date=row["incident_date"],
        filed_date=row["filed_date"], gap_days=gap,
        description=redact(row["description"]))
    text = call_groq(prompt, temperature=0.1, max_tokens=250)
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    try:
        data = json.loads(text)
        qs = data["questions"]
        if not isinstance(qs, list):
            raise ValueError
    except Exception:
        raise RuntimeError("The AI returned an invalid format. Please try again.")
    qs = [str(q) for q in qs if str(q).strip()][:3]
    return [q for q in qs if not FORBIDDEN.search(q)]


# ----------------------------------------------------------------------------
# Streamlit UI
# ----------------------------------------------------------------------------
def main():
    st.set_page_config(page_title="Claim Completeness Checker", page_icon="📋", layout="wide")
    st.title("📋 Insurance Claim Completeness Checker")
    st.info("This tool only reports document completeness and flags items for a human "
            "reviewer. It **never approves or rejects** a claim.")

    with st.sidebar:
        st.header("Settings")
        st.caption(f"Model: `{MODEL_NAME}`")
        st.caption("Required documents come from the rules table below, not from AI.")
        for k, v in DOC_RULES.items():
            with st.expander(f"{k} - required documents"):
                st.write("\n".join(f"- {d}" for d in v))
        if not get_api_key():
            st.warning("GROQ_API_KEY not set - rule checks work, AI features are disabled.")

    up = st.file_uploader("Upload claims CSV", type=["csv"])
    if up is None:
        st.write("Upload `claims.csv` (see `data/claims.csv`) to begin.")
        return
    try:
        raw = pd.read_csv(up)
    except pd.errors.EmptyDataError:
        st.error("The file is empty. Please upload a CSV with claim rows.")
        return
    except Exception as e:
        st.error(f"Could not read the file as CSV: {e}")
        return
    ok, msg = validate_dataframe(raw)
    if not ok:
        st.error(msg)
        return

    st.subheader("1. Data preview")
    st.dataframe(raw, use_container_width=True, height=250)

    res = analyse(raw)

    # --- metrics (pandas only) ---
    st.subheader("2. Completeness summary")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total claims", len(res))
    c2.metric("Complete", int((res.status == "Complete").sum()))
    c3.metric("Incomplete", int((res.status == "Incomplete").sum()))
    c4.metric("Needs attention", int(res.needs_attention.sum()))

    # --- filters ---
    f1, f2, f3 = st.columns(3)
    status_f = f1.multiselect("Status", sorted(res.status.unique()), default=list(sorted(res.status.unique())))
    type_f = f2.multiselect("Policy type", sorted(res.policy_type.unique()), default=list(sorted(res.policy_type.unique())))
    attn_only = f3.checkbox("Needs attention only")
    view = res[res.status.isin(status_f) & res.policy_type.isin(type_f)]
    if attn_only:
        view = view[view.needs_attention]

    show_cols = ["claim_id", "policy_type", "claim_amount", "status",
                 "missing_documents", "attention_flags"]
    if view.empty:
        st.warning("No claims match the selected filters.")
    else:
        st.dataframe(view[show_cols], use_container_width=True, height=350)
    st.download_button("⬇️ Download completeness report (CSV)",
                       res[show_cols].to_csv(index=False).encode("utf-8"),
                       "completeness_report.csv", "text/csv")

    # --- per-claim AI ---
    st.subheader("3. Claim detail & AI assistance")
    if view.empty:
        return
    claim_id = st.selectbox("Select a claim", view["claim_id"].tolist())
    row = res[res.claim_id == claim_id].iloc[0]
    st.write(f"**Status:** {row['status']}  |  **Policy:** {row['policy_type']}  |  "
             f"**Incident:** {row['incident_date']}  |  **Filed:** {row['filed_date']}")
    st.write("**Missing documents (from rules table):** "
             + (row["missing_documents"] or "None"))
    if row["attention_flags"]:
        st.warning("Rule-based flags for human review: " + row["attention_flags"])

    b1, b2, b3 = st.columns(3)
    key = f"{claim_id}"
    if b1.button("📝 Summarise (2 lines)"):
        with st.spinner("Summarising..."):
            try:
                st.session_state[key + "_sum"] = ai_summary(row)
            except RuntimeError as e:
                st.error(str(e))
    if b2.button("✉️ Draft request for missing documents"):
        if not row["missing_list"]:
            st.info("All required documents are present - no request needed.")
        else:
            with st.spinner("Drafting..."):
                try:
                    msg_text, fb = ai_request_message(row)
                    st.session_state[key + "_msg"] = msg_text
                    if fb:
                        st.warning("AI draft failed safety checks; a standard template was used instead.")
                except RuntimeError as e:
                    st.error(str(e))
                    st.session_state[key + "_msg"] = fallback_message(row["claim_id"], row["missing_list"])
                    st.info("Showing the standard template instead.")
    if b3.button("🔍 Check description vs dates"):
        with st.spinner("Checking..."):
            try:
                st.session_state[key + "_inc"] = ai_inconsistencies(row)
            except RuntimeError as e:
                st.error(str(e))

    if key + "_sum" in st.session_state:
        st.markdown("**Summary**")
        st.write(st.session_state[key + "_sum"])
    if key + "_inc" in st.session_state:
        st.markdown("**Questions for the human reviewer**")
        qs = st.session_state[key + "_inc"]
        if qs:
            for q in qs:
                st.write(f"- {q}")
        else:
            st.write("No inconsistencies noticed by the AI. (Human review still applies.)")
    if key + "_msg" in st.session_state:
        st.markdown("**Request message preview**")
        edited = st.text_area("Edit if needed", st.session_state[key + "_msg"], height=260)
        st.download_button("⬇️ Export message (.txt)", edited.encode("utf-8"),
                           f"request_{claim_id}.txt", "text/plain")

    # --- bulk export (template based, no AI needed) ---
    st.subheader("4. Bulk export")
    inc = res[res.status == "Incomplete"]
    st.caption(f"{len(inc)} incomplete claim(s). Bulk file uses the standard template (no AI).")
    if len(inc):
        buf = io.StringIO()
        for _, r in inc.iterrows():
            buf.write(fallback_message(r["claim_id"], r["missing_list"]) + "\n\n" + "=" * 60 + "\n\n")
        st.download_button("⬇️ Export all request messages (.txt)",
                           buf.getvalue().encode("utf-8"), "all_requests.txt", "text/plain")


if __name__ == "__main__":
    main()
