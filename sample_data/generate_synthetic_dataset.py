"""Generates SYNTHETIC transaction data for testing SalamaNet AI. No real people, accounts or money.

Run:  python sample_data/generate_synthetic_dataset.py
Creates synthetic_transactions.csv and .xlsx next to this script. The random seed is fixed, so the
files are identical every run. Planted anomalies and bad rows are listed in EXPECTED below and are
checked by the automated tests.
"""
from pathlib import Path

import numpy as np
import pandas as pd

OUT = Path(__file__).parent
rng = np.random.default_rng(20261210)
START = pd.Timestamp("2026-11-10 00:00")
TOWNS = {"ACC-SYN-001": "Nairobi", "ACC-SYN-002": "Nairobi", "ACC-SYN-003": "Mombasa", "ACC-SYN-004": "Kisumu", "ACC-SYN-005": "Nairobi", "ACC-SYN-006": "Nakuru"}
MEDIAN = {"ACC-SYN-001": 1500, "ACC-SYN-002": 2200, "ACC-SYN-003": 900, "ACC-SYN-004": 3000, "ACC-SYN-005": 1800, "ACC-SYN-006": 1200}
SHOPS = ["Synthetic Mart", "Demo Pharmacy", "Sample Fuel", "Test Kiosk", "Example Utilities"]
rows, n = [], 0


def add(acct, ts, amount, cp, town, typ="Payment", status="Completed", channel="M-Pesa", ref=None, cur="KES"):
    global n
    n += 1
    rows.append({"Receipt No": ref or f"SYN{100000 + n}", "Account": acct, "Amount (KES)": amount, "Currency": cur, "Completion Time": ts.strftime("%Y-%m-%d %H:%M:%S"),
                 "Type": typ, "Status": status, "Recipient": cp, "Town": town, "Channel": channel})


for acct in TOWNS:  # ordinary behaviour: daytime, familiar shops, home town, modest amounts
    for _ in range(int(rng.integers(40, 56))):
        ts = START + pd.Timedelta(days=int(rng.integers(0, 30)), hours=int(rng.integers(7, 20)), minutes=int(rng.integers(0, 60)))
        amt = round(float(rng.lognormal(np.log(MEDIAN[acct]), 0.35)), 2)
        add(acct, ts, amt, SHOPS[int(rng.integers(0, len(SHOPS)))], TOWNS[acct], typ=["Payment", "Paybill", "Transfer"][int(rng.integers(0, 3))])

for k in range(4):  # a brand-new account: too little history for a baseline
    add("ACC-SYN-007", START + pd.Timedelta(days=25 + k, hours=10), round(float(rng.integers(500, 900)), 2), "Synthetic Mart", "Eldoret")

# ---- planted anomalies --------------------------------------------------------------------------
add("ACC-SYN-002", pd.Timestamp("2026-12-02 02:41"), 185000.00, "Unknown Recipient Ltd", "Nairobi", typ="Transfer", ref="SYN-ANOM-LARGE")      # huge, night, new recipient
for k in range(6):                                                                                                                              # 6 transfers in 5 minutes
    add("ACC-SYN-003", pd.Timestamp("2026-12-03 14:10") + pd.Timedelta(minutes=k), 4800.00 + k * 37, f"Quick Payee {k}", "Mombasa", typ="Transfer", ref=f"SYN-ANOM-RAPID{k}")
for k in range(4):                                                                                                                              # same payment 4 times in 30 minutes
    add("ACC-SYN-004", pd.Timestamp("2026-12-04 11:00") + pd.Timedelta(minutes=10 * k), 7500.00, "Sample Fuel", "Kisumu", ref=f"SYN-ANOM-REPEAT{k}")
add("ACC-SYN-005", pd.Timestamp("2026-12-05 09:00"), 2100.00, "Synthetic Mart", "Nairobi", ref="SYN-ANOM-LOC1")                                    # Nairobi then Mombasa 2 hours later
add("ACC-SYN-005", pd.Timestamp("2026-12-05 11:05"), 2300.00, "Demo Pharmacy", "Mombasa", ref="SYN-ANOM-LOC2")
add("ACC-SYN-006", pd.Timestamp("2026-12-06 13:00"), 750000.00, "Test Kiosk", "Nakuru", typ="Transfer", ref="SYN-ANOM-ABSOLUTE")                    # above the default alert limit

# ---- deliberately bad rows (should be rejected by the importer) ---------------------------------
add("ACC-SYN-001", pd.Timestamp("2026-12-07 10:00"), -500.00, "Synthetic Mart", "Nairobi", ref="SYN-BAD-NEGATIVE")
add("ACC-SYN-001", pd.Timestamp("2026-12-07 10:05"), 800.00, "Synthetic Mart", "Nairobi", ref="SYN-BAD-STATUS", status="Mystery")
add("ACC-SYN-001", pd.Timestamp("2026-12-07 10:10"), 800.00, "Synthetic Mart", "Nairobi", ref="SYN-BAD-CURRENCY", cur="KENYA")
add("ACC-SYN-001", pd.Timestamp("2026-12-07 10:15"), 800.00, "Synthetic Mart", "Nairobi", ref="SYN-BAD-NOREF-PLACEHOLDER")
add("ACC-SYN-001", pd.Timestamp("2026-12-07 10:20"), 800.00, "Synthetic Mart", "Nairobi", ref="SYN-BAD-DATE-PLACEHOLDER")
df = pd.DataFrame(rows)
df.loc[df["Receipt No"] == "SYN-BAD-NOREF-PLACEHOLDER", "Receipt No"] = ""
df.loc[df["Receipt No"] == "SYN-BAD-DATE-PLACEHOLDER", "Completion Time"] = "not a date"
dup = df[df["Receipt No"] == "SYN-ANOM-LARGE"].copy()          # a reference reused later in the same file
dup["Amount (KES)"] = 99.0
df = pd.concat([df, dup], ignore_index=True)
df = df.sample(frac=1, random_state=7).reset_index(drop=True)  # shuffled, as real exports often are
df.to_csv(OUT / "synthetic_transactions.csv", index=False)
df.to_excel(OUT / "synthetic_transactions.xlsx", index=False)

EXPECTED = {"rows_in_file": len(df), "rejected_rows": 6, "valid_rows": len(df) - 6, "flagged_references": ["SYN-ANOM-LARGE", "SYN-ANOM-ABSOLUTE"]}
print("Wrote", len(df), "synthetic rows.", EXPECTED)
