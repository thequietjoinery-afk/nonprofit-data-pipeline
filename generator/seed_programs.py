"""Create the fictional nonprofit's programs as Campaigns: parent = program, child = program at a site.
Safe to re-run: anything that already exists is skipped."""
from sf_client import Salesforce

# Enrollment target per site for the whole period (Jan 2024 onward)
PROGRAMS = {"Digital Skills": 60, "Job Readiness": 50, "Career Coaching": 40}
STATES = ["CA", "MI", "AZ", "GA", "SD"]
START_DATE = "2024-01-01"
# (label, is_default, counts_as_responded, sort_order)
STATUSES = [("Enrolled", True, False, 10), ("Completed", False, True, 11), ("Dropped", False, False, 12)]


def synthetic_campaigns(sf):
    rows = sf.query("SELECT Id, Name FROM Campaign WHERE Data_Source__c = 'Synthetic'")
    return {r["Name"]: r["Id"] for r in rows}


def main():
    sf = Salesforce()
    found = synthetic_campaigns(sf)

    # 1. Parent campaigns = programs
    new_parents = [
        {"Name": p, "Status": "In Progress", "IsActive": True,
         "StartDate": START_DATE, "Data_Source__c": "Synthetic"}
        for p in PROGRAMS if p not in found
    ]
    if new_parents:
        sf.insert("Campaign", new_parents)
        found = synthetic_campaigns(sf)

    # 2. Child campaigns = each program at each site
    new_children = []
    for program, target in PROGRAMS.items():
        for state in STATES:
            name = f"{program} - {state}"
            if name not in found:
                new_children.append({
                    "Name": name, "ParentId": found[program], "Status": "In Progress",
                    "IsActive": True, "StartDate": START_DATE, "Site_State__c": state,
                    "Enrollment_Target__c": target, "Data_Source__c": "Synthetic",
                })
    child_ids = sf.insert("Campaign", new_children) if new_children else []

    # 3. Enrollment statuses on each new site
    statuses = [
        {"CampaignId": cid, "Label": label, "IsDefault": default,
         "HasResponded": responded, "SortOrder": order}
        for cid in child_ids for label, default, responded, order in STATUSES
    ]
    if statuses:
        sf.insert("CampaignMemberStatus", statuses)

    print(f"Programs created: {len(new_parents)} | Sites created: {len(new_children)} | Statuses added: {len(statuses)}")


if __name__ == "__main__":
    main()
