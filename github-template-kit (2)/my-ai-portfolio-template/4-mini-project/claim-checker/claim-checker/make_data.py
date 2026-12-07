"""Generates data/claims.csv (synthetic, 90 rows). No real personal data."""
import random
from datetime import date, timedelta
import pandas as pd

random.seed(52)
RULES = {
    "Motor": ["Claim Form", "Policy Copy", "RC Book", "Driving Licence", "FIR", "Repair Estimate", "Photos"],
    "Health": ["Claim Form", "Hospital Bill", "Discharge Summary", "Doctor Prescription", "ID Proof", "Diagnostic Reports"],
    "Home": ["Claim Form", "Policy Copy", "Property Ownership Proof", "Damage Photos", "Repair Estimate", "ID Proof"],
}
DESC = {
    "Motor": [
        "Car was hit from behind at a signal; rear bumper and boot damaged.",
        "Two-wheeler skidded on a wet road near the flyover and the front fork bent.",
        "Parked car was damaged by a speeding truck overnight; left door dented.",
        "Windshield cracked after a stone hit it on the highway.",
        "Vehicle collided with a divider while avoiding a stray animal.",
        "Car side mirror and headlight broken in a parking lot collision.",
    ],
    "Health": [
        "Admitted with high fever and diagnosed with dengue; stayed 4 days in hospital.",
        "Emergency appendicitis surgery performed; discharged after 3 days.",
        "Fractured wrist after a fall at home; cast applied and physiotherapy advised.",
        "Hospitalised for severe food poisoning and dehydration for 2 days.",
        "Planned cataract surgery in the left eye as a day-care procedure.",
        "Chest pain led to an overnight stay for cardiac observation.",
    ],
    "Home": [
        "Water pipe burst in the kitchen and damaged the wooden cabinets and flooring.",
        "Short circuit caused a small fire in the living room; walls and sofa damaged.",
        "Heavy rain caused roof leakage and ceiling damage in the bedroom.",
        "Burglary reported; door lock broken and electronics stolen.",
        "Cyclone winds broke the balcony glass and damaged the false ceiling.",
        "Lift cable accident damaged the entrance lobby tiles and a wall.",
    ],
}
AMT = {"Motor": (8000, 250000), "Health": (15000, 600000), "Home": (10000, 900000)}
rows = []
for i in range(1, 91):
    ptype = random.choices(["Motor", "Health", "Home"], weights=[40, 35, 25])[0]
    inc = date(2025, 1, 1) + timedelta(days=random.randint(0, 420))
    filed = inc + timedelta(days=random.randint(1, 30))
    req = RULES[ptype][:]
    docs = req[:]
    desc = random.choice(DESC[ptype])
    # scenario mix
    r = random.random()
    if r < 0.25:
        pass                                   # complete
    elif r < 0.80:
        for d in random.sample(req, random.randint(1, 3)):
            docs.remove(d)                     # some missing
    elif r < 0.85:
        docs = []                              # nothing submitted
    if random.random() < 0.15:                 # extra, non-required doc
        docs.append("Bank Passbook")
    random.shuffle(docs)
    rows.append(dict(claim_id=f"CLM{1000+i}", policy_type=ptype,
                     claim_amount=random.randrange(*AMT[ptype], 500),
                     incident_date=inc, filed_date=filed,
                     documents=";".join(docs), description=desc))
df = pd.DataFrame(rows)

# ---- hand-planted edge cases ----
def setrow(idx, **kw):
    for k, v in kw.items():
        df.at[idx, k] = v
# filed BEFORE incident (date inconsistency)
for idx in (4, 21, 47, 63):
    inc = pd.to_datetime(df.at[idx, "incident_date"])
    setrow(idx, filed_date=(inc - timedelta(days=random.randint(2, 15))).date())
# every document present (explicit)
for idx in (9, 30, 55, 72):
    setrow(idx, documents=";".join(RULES[df.at[idx, "policy_type"]]))
# description date contradicts incident_date
setrow(12, description="Accident happened on 3 March 2024 when the car hit a pole near my house.")
setrow(33, description="The fire broke out last week but I am filing only now after several months.")
setrow(58, description="Admitted yesterday for surgery; the claim is for a hospital stay in 2023.")
# very late filing
setrow(40, filed_date=(pd.to_datetime(df.at[40, "incident_date"]) + timedelta(days=210)).date())
# privacy test rows (fake names / policy numbers -> must be redacted before API call)
setrow(15, description="Mr. Ramesh Kumar reports his car (Policy No. POL-4821937) was hit at a junction. Call 9876543210.")
setrow(27, description="My name is Anitha Raj, policy number HLT/2025/778812; I was hospitalised for 3 days. Email anitha.raj@example.com")
# messy documents field: case/spacing/trailing semicolon
setrow(18, documents=" claim form ; POLICY COPY;rc book; ")
# empty description
setrow(70, description="")
df.loc[df.documents == "", "documents"] = ""
df.to_csv("data/claims.csv", index=False)
print(df.shape); print(df.policy_type.value_counts())
