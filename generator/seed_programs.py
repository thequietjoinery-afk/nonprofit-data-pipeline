"""Create the fictional nonprofit's programs as Campaigns: parent = program, child = program at a site.
Safe to re-run: existing records are skipped and site targets are kept in sync with PROGRAMS."""
from sf_client import Salesforce

# Enrollment target per site for the whole period (Jan 2024 onward).
# Kept small so everything fits in Developer Edition storage (5 MB).
PROGRAMS = {"Digital Skills": 20, "Job Readiness": 16, "Career Coaching": 12}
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

    # 4. Keep existing site targets in sync with PROGRAMS
    sites = sf.query("SELECT Id, Enrollment_Target__c, Parent.Name FROM Campaign "
                     "WHERE Data_Source__c = 'Synthetic' AND ParentId != null")
    fixes = [{"Id": s["Id"], "Enrollment_Target__c": PROGRAMS[s["Parent"]["Name"]]}
             for s in sites if s["Enrollment_Target__c"] != PROGRAMS[s["Parent"]["Name"]]]
    if fixes:
        sf.update("Campaign", fixes)

    print(f"Programs created: {len(new_parents)} | Sites created: {len(new_children)} | "
          f"Statuses added: {len(statuses)} | Targets updated: {len(fixes)}")


if __name__ == "__main__":
    main()
