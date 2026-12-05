"""Create participants (Contacts) and enrollments (Campaign Members). Planted:
- Digital Skills enrolls ~40% less from July 2024 (Reach pattern)
- Evening cohort drops out more often
- 5 duplicate participants and 8 enrollments missing a date (QA issues)
Skips if enrollments already exist; otherwise removes leftovers from failed runs first."""
import random
import re
from datetime import date
from faker import Faker
from sf_client import Salesforce

random.seed(7)
Faker.seed(7)
fake = Faker("en_US")
START = date(2024, 1, 1)
DUPLICATES, MISSING_DATES = 5, 8


def months_until(today):
    months, y, m = [], START.year, START.month
    while (y, m) <= (today.year, today.month):
        months.append((y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return months


def clean_up_failed_runs(sf):
    leftovers = [r["Id"] for r in sf.query("SELECT Id FROM Contact WHERE Data_Source__c = 'Synthetic'")]
    if leftovers:
        sf.delete(leftovers)
        print(f"Removed {len(leftovers)} participants left over from a failed run.")
    orphans = [r["Id"] for r in sf.query(
        "SELECT Id FROM Account WHERE RecordType.DeveloperName = 'HH_Account' "
        "AND CreatedDate = LAST_N_DAYS:3 "
        "AND Id NOT IN (SELECT AccountId FROM Contact WHERE AccountId != null)")]
    if orphans:
        sf.delete(orphans)
        print(f"Removed {len(orphans)} empty households left over from failed runs.")


def main():
    sf = Salesforce()
    if sf.query("SELECT Id FROM CampaignMember WHERE Campaign.Data_Source__c = 'Synthetic' LIMIT 1"):
        raise SystemExit("Synthetic enrollments already exist - skipping.")
    clean_up_failed_runs(sf)

    today = date.today()
    months = months_until(today)
    sites = sf.query("SELECT Id, Site_State__c, Enrollment_Target__c, Parent.Name FROM Campaign "
                     "WHERE Data_Source__c = 'Synthetic' AND ParentId != null")

    # 1. Plan enrollments per site (Digital Skills slows from July 2024)
    plan = []
    for site in sites:
        ds = site["Parent"]["Name"] == "Digital Skills"
        weights = [0.6 if ds and (y, m) >= (2024, 7) else 1.0 for y, m in months]
        n = round(site["Enrollment_Target__c"] * sum(weights) / len(weights) * random.uniform(0.95, 1.05))
        for y, m in random.choices(months, weights=weights, k=n):
            plan.append((site, min(date(y, m, random.randint(1, 28)), today)))

    # 2. Participants: one per enrollment; ~10% join a second program in their state
    contacts, links, by_state, taken = [], [], {}, set()
    for site, when in plan:
        state = site["Site_State__c"]
        idx = random.choice(by_state[state]) if by_state.get(state) and random.random() < 0.10 else None
        if idx is None or (idx, site["Id"]) in taken:
            first, last = fake.first_name(), fake.last_name()
            local = re.sub(r"[^a-z.]", "", f"{first}.{last}".lower())
            contacts.append({"FirstName": first, "LastName": last,
                             "Email": f"{local}.{len(contacts)}@example.org",
                             "MailingState": state, "Data_Source__c": "Synthetic"})
            idx = len(contacts) - 1
            by_state.setdefault(state, []).append(idx)
        taken.add((idx, site["Id"]))
        links.append((idx, site, when))

    contact_ids = sf.insert("Contact", contacts)

    # Planted QA issue: same person entered twice with a typo in the first name
    dupes = [{**c, "FirstName": c["FirstName"][:-1]} for c in random.sample(contacts, DUPLICATES)]
    try:
        sf.insert("Contact", dupes)
    except SystemExit as e:
        print(f"Warning: duplicates not created ({e})")

    # 3. Enrollments (older than 4 months are finished; evening drops out more)
    members = []
    for idx, site, when in links:
        cohort = "Evening" if random.random() < 0.4 else "Daytime"
        if (today - when).days < 120:
            status = "Enrolled"
        else:
            drop = 0.30 if cohort == "Evening" else 0.20
            status = "Dropped" if random.random() < drop else "Completed"
        members.append({"ContactId": contact_ids[idx], "CampaignId": site["Id"], "Status": status,
                        "Cohort__c": cohort, "Enrollment_Date__c": when.isoformat()})
    for m in random.sample(members, MISSING_DATES):
        m["Enrollment_Date__c"] = None  # Planted QA issue
    sf.insert("CampaignMember", members)

    # 4. Tag the household Accounts that NPSP created automatically
    rows = sf.query("SELECT AccountId FROM Contact WHERE Data_Source__c = 'Synthetic' AND AccountId != null")
    households = sorted({r["AccountId"] for r in rows})
    sf.update("Account", [{"Id": a, "Data_Source__c": "Synthetic"} for a in households])

    print(f"Participants: {len(contacts)} (+{DUPLICATES} duplicates) | "
          f"Enrollments: {len(members)} | Households tagged: {len(households)}")


if __name__ == "__main__":
    main()
