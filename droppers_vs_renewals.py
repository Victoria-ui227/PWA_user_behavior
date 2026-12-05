# %% [markdown]
# # Droppers vs active agents: renewal retention and loss reasons
# Renewals: "Q4 2026 RENEWALS" (SEPTEMBER, OCTOBER, NOVEMBER tabs), one row per policy due.
# Agents: Nov 12 enriched file. Tab 1 = droppers (no sale since Sep 30), tab 2 = low-freq buyers (still active).
#
# Timing caveat: the dropper label means "no sale since Sep 30". A policy renewed ON LAMI in Oct/Nov
# is a sale, so droppers will show ~0% Oct/Nov retention by construction.
#   - Retention comparison  -> SEPTEMBER cohort (renewal mostly happened before the label window).
#   - Loss reasons / contact outcomes -> all months (why they lost, not whether).
# Export both Google Sheets as .xlsx (File > Download > Microsoft Excel) and set the paths below.

# %%
import re
import numpy as np
import pandas as pd
from scipy.stats import chi2_contingency

RENEWALS_XLSX = "Q4 2026 RENEWALS.xlsx"
DROPPERS_XLSX = "Droppers + low-freq enriched.xlsx"   # Nov 12 file from Zarko

pd.set_option("display.max_rows", 100, "display.width", 160)

# %% [markdown]
# ## 1. Load and harmonise the renewal months

# %%
RENAME = {
    # October / September names -> November names
    "DATE RN SENT": "RN SENT DATE",
    "RN SENT": "RENEWAL NOTICE",           # September
    "RENEWED ON": "RENEWED ON (DATE)",
    "SENT TO OPS": "REQUESTED OPS",
    "WHO CALLED 1st time": "Contacte by",
    "DATE": "Date of first call",
    "UW SWITCHED TO": "UW SWITCH",          # September
}
KEEP = ["ID", "Vehicle registration", "To", "RENEWED ON (DATE)", "Renewal Lead Time",
        "Underwriter", "UW SWITCH", "Product name", "Tenant", "Agent name", "Phone", "Email",
        "GWP (KSh)", "NEW PREMIUM", "RENEWAL NOTICE", "RENEWAL STAGE", "STATUS",
        "CONTACT OUTCOME", "FEEDBACK DROPDOWN", "CURRENT REASON", "LOSS REASON",
        "FOLLOW UP ATTEMPTS", "Contacte by"]

frames = []
for month in ["SEPTEMBER", "OCTOBER", "NOVEMBER"]:
    df = pd.read_excel(RENEWALS_XLSX, sheet_name=month, dtype=str)
    df.columns = df.columns.str.strip()
    df = df.rename(columns=RENAME)
    missing = [c for c in KEEP if c not in df.columns]
    if missing:
        print(f"{month}: missing {missing}")
    df = df.reindex(columns=KEEP)
    df["month"] = month[:3].title()
    frames.append(df)

ren = pd.concat(frames, ignore_index=True)
ren = ren[ren["ID"].notna() & ren["STATUS"].notna()]          # drop blank tail rows

def to_num(s):
    return pd.to_numeric(s.astype(str).str.replace(r"[^\d.\-]", "", regex=True), errors="coerce")

ren["GWP"] = to_num(ren["GWP (KSh)"])
ren["NEW_PREMIUM"] = to_num(ren["NEW PREMIUM"])

# Status -> 4 buckets
st = ren["STATUS"].str.strip().str.upper()
ren["status"] = np.select(
    [st.eq("RENEWED"), st.str.startswith("LOST"), st.str.contains("NO ACTIVE")],
    ["Renewed", "Lost", "Lapsed"], default="Open")
print(ren.groupby(["month", "status"]).size().unstack(fill_value=0))
print("\nUnmapped STATUS values (should be only open/active ones):")
print(st[ren["status"].eq("Open")].value_counts())

# Duplicate policy rows across months?
dups = ren[ren.duplicated("ID", keep=False)].sort_values("ID")
print(f"\nPolicy IDs in more than one month: {dups['ID'].nunique()}")

# %% [markdown]
# ## 2. Clean loss reasons

# %%
def clean_reason(x):
    if pd.isna(x) or not str(x).strip():
        return "Not recorded"
    s = re.sub(r"\s+", " ", str(x).strip().lower())
    fixes = {
        "wrife off": "written off", "write off": "written off", "written off": "written off",
        "product unavailabe": "product unavailable",
        "externally insured": "purchased outside lami",
        "vehicle sold": "vehicle sold",
        "no response": "no response",
    }
    return fixes.get(s, s).capitalize()

for c in ["LOSS REASON", "CURRENT REASON", "CONTACT OUTCOME", "FEEDBACK DROPDOWN"]:
    ren[c + "_clean"] = ren[c].map(clean_reason)

print(ren.loc[ren.status.isin(["Lost", "Lapsed"]), "LOSS REASON_clean"].value_counts())

# %% [markdown]
# ## 3. Agent keys (phone = last 9 digits, email fallback)

# %%
def phone_key(x):
    if pd.isna(x):
        return np.nan
    runs = re.findall(r"\d{9,}", str(x).replace(" ", ""))   # handles '+2540720...', '2547...', '07...'
    return runs[0][-9:] if runs else np.nan

def email_key(x):
    return str(x).strip().lower() if pd.notna(x) and "@" in str(x) else np.nan

ren["phone_key"] = ren["Phone"].map(phone_key)
ren["email_key"] = ren["Email"].map(email_key)

# %% [markdown]
# ## 4. Load droppers and active agents

# %%
drop = pd.read_excel(DROPPERS_XLSX, sheet_name="Droppers (no sales since Sep30)", dtype=str)
act = pd.read_excel(DROPPERS_XLSX, sheet_name="Low-freq buyers (enriched)", dtype=str)
drop["group"] = "Dropper"
act["group"] = "Active"
agents = pd.concat([drop, act], ignore_index=True)
agents.columns = agents.columns.str.strip()

# Remove test / internal accounts
test = (agents["user_name"].str.contains("test|ivana agent", case=False, na=False)
        | agents["email"].str.contains("mailinator|\\+intagent", case=False, na=False))
agents = agents[~test].copy()

agents["phone_key"] = agents["phone_number"].map(phone_key)
agents["email_key"] = agents["email"].map(email_key)
for c in ["all_sales_alltime", "pwa_sales", "old_platform_sales", "sales_since_sep30"]:
    if c in agents:
        agents[c] = pd.to_numeric(agents[c], errors="coerce")

# One row per key (droppers win ties, they're the group we care about)
agents = agents.sort_values("group", ascending=False)   # 'Dropper' > 'Active'
by_phone = agents.dropna(subset=["phone_key"]).drop_duplicates("phone_key").set_index("phone_key")
by_email = agents.dropna(subset=["email_key"]).drop_duplicates("email_key").set_index("email_key")

# %% [markdown]
# ## 5. Match renewals to agents

# %%
ren["group"] = ren["phone_key"].map(by_phone["group"])
ren["match_on"] = np.where(ren["group"].notna(), "phone", None)
email_grp = ren["email_key"].map(by_email["group"])
fill = ren["group"].isna() & email_grp.notna()
ren.loc[fill, "group"] = email_grp[fill]
ren.loc[fill, "match_on"] = "email"

internal = ren["Email"].str.contains("lami.world", case=False, na=False)
ren.loc[ren["group"].isna() & internal, "group"] = "Internal agent"
ren["group"] = ren["group"].fillna("Not in dropper file")

print("Policies by group:")
print(ren.groupby(["group", "match_on"], dropna=False).size())
print(f"\nMatch rate: {ren['group'].isin(['Dropper','Active']).mean():.0%} of policies")
print(ren.drop_duplicates("phone_key").group.value_counts().rename("agents"))

# %% [markdown]
# ## 6. Retention by group
# Retention = renewed / (renewed + lost + lapsed); open policies excluded.
# Read the SEPTEMBER rows as the fair comparison; Oct/Nov dropper retention is ~0 by definition.

# %%
closed = ren[ren.status.ne("Open")]

def retention_table(d):
    g = d.groupby("group")
    out = pd.DataFrame({
        "policies": g.size(),
        "agents": g["phone_key"].nunique(),
        "renewed": g["status"].apply(lambda s: s.eq("Renewed").sum()),
        "lost": g["status"].apply(lambda s: s.eq("Lost").sum()),
        "lapsed": g["status"].apply(lambda s: s.eq("Lapsed").sum()),
        "gwp_due": g["GWP"].sum(),
        "gwp_renewed": d[d.status.eq("Renewed")].groupby("group")["GWP"].sum(),
    }).fillna(0)
    out["retention"] = out.renewed / out.policies
    out["gwp_retention"] = out.gwp_renewed / out.gwp_due
    out["lapsed_share"] = out.lapsed / out.policies
    return out.round(3)

for m in ["Sep", "Oct", "Nov"]:
    print(f"\n=== {m} ===")
    print(retention_table(closed[closed.month.eq(m)]))

# Sanity check: droppers with renewals ON Lami in Oct/Nov contradict the label
odd = closed[(closed.group.eq("Dropper")) & closed.month.isin(["Oct", "Nov"]) & closed.status.eq("Renewed")]
print(f"\nDropper policies marked RENEWED in Oct/Nov: {len(odd)}  (check: renewal under another login, ops-issued, or stale label)")
print(odd[["month", "Agent name", "Vehicle registration", "RENEWED ON (DATE)", "GWP"]].head(20))

# %% [markdown]
# ### Is the September difference real? (chi-square, renewed vs not)

# %%
sep = closed[closed.month.eq("Sep") & closed.group.isin(["Dropper", "Active"])]
ct = pd.crosstab(sep.group, sep.status.eq("Renewed"))
print(ct)
if ct.shape == (2, 2):
    chi2, p, *_ = chi2_contingency(ct)
    print(f"chi2={chi2:.2f}, p={p:.4f}")

# %% [markdown]
# ## 7. Agent-level view (pooled numbers can be driven by a few big agents)

# %%
agent_lvl = (closed[closed.group.isin(["Dropper", "Active"])]
             .groupby(["group", "phone_key"])
             .agg(agent=("Agent name", "first"), policies=("ID", "count"),
                  renewed=("status", lambda s: s.eq("Renewed").sum()),
                  gwp_due=("GWP", "sum"),
                  gwp_lost=("GWP", lambda x: x[closed.loc[x.index, "status"].ne("Renewed")].sum()))
             .reset_index())
agent_lvl["retention"] = agent_lvl.renewed / agent_lvl.policies

print(agent_lvl.groupby("group").agg(
    agents=("phone_key", "count"),
    median_policies=("policies", "median"),
    median_retention=("retention", "median"),
    zero_renewals=("renewed", lambda s: (s == 0).mean()),
).round(2))

print("\nAgents with 3+ policies due:")
print(agent_lvl[agent_lvl.policies >= 3].groupby("group")["retention"].describe().round(2))

# %% [markdown]
# ## 8. Why were policies lost? (all months, lost + lapsed)

# %%
lost = ren[ren.status.isin(["Lost", "Lapsed"]) & ren.group.isin(["Dropper", "Active"])]

reasons = pd.crosstab(lost["LOSS REASON_clean"], lost.group, normalize="columns").mul(100).round(1)
reasons["n"] = lost["LOSS REASON_clean"].value_counts()
print(reasons.sort_values("n", ascending=False))

print("\nContact outcome (did we reach the agent?):")
print(pd.crosstab(lost["CONTACT OUTCOME_clean"], lost.group, normalize="columns").mul(100).round(1))

print("\nFeedback dropdown:")
print(pd.crosstab(lost["FEEDBACK DROPDOWN_clean"], lost.group, normalize="columns").mul(100).round(1))

# Keywords in free-text feedback that hint at agent churn
churn_kw = "no longer|left lami|stopped|another platform|moved to|not placing|direct to"
ren["churn_mention"] = ren["CURRENT REASON"].fillna("").str.contains(churn_kw, case=False) \
                     | ren["FEEDBACK DROPDOWN"].fillna("").str.contains(churn_kw, case=False)
print("\nShare of policies with agent-churn wording:")
print(ren[ren.group.isin(["Dropper", "Active"])].groupby("group")["churn_mention"].mean().round(3))

# %% [markdown]
# ## 9. Dropper win-back list: droppers whose clients are walking

# %%
hit = (agent_lvl[agent_lvl.group.eq("Dropper")]
       .merge(agents[["phone_key", "user_name", "county", "all_sales_alltime", "pwa_sales", "last_sale_date"]],
              on="phone_key", how="left")
       .sort_values("gwp_lost", ascending=False))
print(hit.head(25)[["agent", "county", "policies", "renewed", "gwp_lost", "all_sales_alltime", "last_sale_date"]])

# December book of these droppers (call before it expires)
dec = pd.read_excel(RENEWALS_XLSX, sheet_name="DECEMBER", dtype=str)
dec.columns = dec.columns.str.strip()
dec["phone_key"] = dec["Phone"].map(phone_key)
dec["GWP"] = to_num(dec["GWP (KSh)"])
dec_drop = dec[dec.phone_key.isin(hit.phone_key)]
print(f"\nDecember policies held by droppers: {len(dec_drop)}, GWP {dec_drop.GWP.sum():,.0f}")

with pd.ExcelWriter("droppers_vs_renewals_output.xlsx") as xw:
    ren.to_excel(xw, sheet_name="policy_level", index=False)
    agent_lvl.to_excel(xw, sheet_name="agent_level", index=False)
    reasons.to_excel(xw, sheet_name="loss_reasons_by_group")
    hit.to_excel(xw, sheet_name="dropper_winback", index=False)
    dec_drop.to_excel(xw, sheet_name="dec_policies_droppers", index=False)
