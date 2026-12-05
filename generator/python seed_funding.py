"""Create fictional funders (Accounts) and grants (Opportunities, Grant record type).
Spending and deliverables are calculated from today's date. Safe to re-run."""
import random
from datetime import date
from sf_client import Salesforce

random.seed(42)
GRANT_START_FIELD = "npsp__Grant_Period_Start_Date__c"
GRANT_END_FIELD = "npsp__Grant_Period_End_Date__c"

FUNDERS = [
    "Brightwater Foundation (fictional)", "Northline Community Trust (fictional)",
    "Cedar and Pine Fund (fictional)", "Meridian Workforce Fund (fictional)",
    "Saltmarsh Family Foundation (fictional)", "Copperleaf Giving Circle (fictional)",
    "Ridgeway Opportunity Fund (fictional)", "Tallgrass Civic Foundation (fictional)",
]

# (funder index, program, start, end, amount, planted pattern)
GRANTS = [
    (0, "Digital Skills",  "2024-01-01", "2024-12-31", 150000, None),
    (1, "Job Readiness",   "2024-01-01", "2024-12-31", 120000, None),
    (2, "Career Coaching", "2024-01-01", "2024-12-31",  90000, None),
    (3, "Digital Skills",  "2024-01-01", "2024-12-31", 100000, None),
    (4, "Job Readiness",   "2024-01-01", "2024-12-31",  60000, None),  # churn: never renewed
    (0, "Digital Skills",  "2025-01-01", "2026-12-31", 300000, None),
    (1, "Job Readiness",   "2025-01-01", "2026-12-31", 250000, None),
    (2, "Career Coaching", "2025-01-01", "2026-12-31", 180000, None),
    (3, "Digital Skills",  "2025-01-01", "2026-12-31", 200000, None),
    (5, "Career Coaching", "2026-03-01", "2027-02-28",  80000, None),
    (6, "Job Readiness",   "2026-06-01", "2027-05-31", 120000, "overspend"),  # ~80% spent at ~50% time
    (7, "Digital Skills",  "2026-01-01", "2026-12-31", 100000, "behind"),     # deliverables well behind
]


def by_name(sf, soql):
    return {r["Name"]: r["Id"] for r in sf.query(soql)}


def record_type_id(sf, sobject, developer_name):
    rows = sf.query(f"SELECT Id FROM RecordType WHERE SobjectType = '{sobject}' "
                    f"AND DeveloperName = '{developer_name}'")
    if not rows:
        raise SystemExit(f"Record type '{developer_name}' not found on {sobject}.")
    return rows[0]["Id"]


def progress(start, end, today):
    s, e = date.fromisoformat(start), date.fromisoformat(end)
    return min(max((today - s).days / (e - s).days, 0.0), 1.0)


def main():
    sf = Salesforce()
    today = date.today()
    org_rt = record_type_id(sf, "Account", "Organization")
    grant_rt = record_type_id(sf, "Opportunity", "Grant")
    programs = by_name(sf, "SELECT Id, Name FROM Campaign WHERE Data_Source__c = 'Synthetic' AND ParentId = null")

    # 1. Funders
    accounts = by_name(sf, "SELECT Id, Name FROM Account WHERE Data_Source__c = 'Synthetic'")
    new_funders = [{"Name": f, "RecordTypeId": org_rt, "Data_Source__c": "Synthetic"}
                   for f in FUNDERS if f not in accounts]
    if new_funders:
        sf.insert("Account", new_funders)
        accounts = by_name(sf, "SELECT Id, Name FROM Account WHERE Data_Source__c = 'Synthetic'")

    # 2. Grants
    existing = by_name(sf, "SELECT Id, Name FROM Opportunity WHERE Data_Source__c = 'Synthetic'")
    new_grants = []
    for f_idx, program, start, end, amount, pattern in GRANTS:
        funder = FUNDERS[f_idx]
        name = f"{funder.replace(' (fictional)', '')} - {program} {start[:4]}"
        if name in existing:
            continue
        elapsed = progress(start, end, today)
        spend_factor = 1.55 if pattern == "overspend" else random.uniform(0.92, 1.05)
        deliv_factor = 0.45 if pattern == "behind" else random.uniform(0.95, 1.05)
        target = round(amount / 2500)
        new_grants.append({
            "Name": name, "RecordTypeId": grant_rt, "AccountId": accounts[funder],
            "CampaignId": programs[program], "StageName": "Closed Won", "CloseDate": start,
            "Amount": amount, GRANT_START_FIELD: start, GRANT_END_FIELD: end,
            "Amount_Spent__c": round(min(amount, amount * elapsed * spend_factor), 2),
            "Deliverables_Target__c": target,
            "Deliverables_Completed__c": round(target * elapsed * deliv_factor),
            "Data_Source__c": "Synthetic",
        })
    if new_grants:
        sf.insert("Opportunity", new_grants)

    print(f"Funders created: {len(new_funders)} | Grants created: {len(new_grants)}")


if __name__ == "__main__":
    main()
