"""Daily activity for the synthetic nonprofit. Runs first in the daily pipeline, before ingest.
1. 0-3 new enrollments (Digital Skills less likely), each with a new participant and a pre survey
2. Enrollments older than 120 days finish: Completed or Dropped (evening drops out more), with a post survey
3. Active grants: spending and deliverables move forward (planted: Ridgeway overspends, Tallgrass falls behind)
4. About 1 new enrollment in 10 is saved without a date (planted QA issue)
Safe to re-run on the same day: new enrollments are only created once per day."""
import random
import re
import uuid
from datetime import date, timedelta
from faker import Faker
from google.cloud import bigquery
from sf_client import Salesforce

PROJECT = "the-quiet-joinery-portfolio"
SURVEY_TABLE = f"{PROJECT}.raw.survey_responses"
MAX_PARTICIPANTS = 300  # guard for the 5 MB Developer Edition storage limit
SPEND_FACTOR = {"Ridgeway": 1.55}         # planted: overspending
DELIVERABLE_FACTOR = {"Tallgrass": 0.45}  # planted: deliverables behind
SURVEY_SCHEMA = [
    ("response_id", "STRING"), ("contact_id", "STRING"), ("campaign_id", "STRING"),
    ("survey_type", "STRING"), ("submitted_date", "DATE"), ("confidence", "INT64"),
    ("job_readiness", "INT64"), ("skills_self_rating", "INT64"), ("satisfaction", "INT64"),
    ("data_source", "STRING"),
]

TODAY = date.today()
rng = random.Random(TODAY.toordinal())
Faker.seed(TODAY.toordinal())
fake = Faker("en_US")


def score(mean):
    return max(1, min(5, round(rng.gauss(mean, 0.8))))


def survey_row(contact_id, site_id, kind, gain):
    base = 2.6 + gain
    return {
        "response_id": str(uuid.uuid4()), "contact_id": contact_id, "campaign_id": site_id,
        "survey_type": kind, "submitted_date": TODAY.isoformat(),
        "confidence": score(base), "job_readiness": score(base), "skills_self_rating": score(base),
        "satisfaction": score(3.9) if kind == "post" else None, "data_source": "Synthetic",
    }


def new_enrollments(sf, surveys):
    if sf.query("SELECT Id FROM CampaignMember WHERE Campaign.Data_Source__c = 'Synthetic' "
                "AND CreatedDate = TODAY LIMIT 1"):
        return "new enrollments: skipped (already created today)"
    count = rng.choice([0, 1, 1, 2, 2, 3])
    existing = len(sf.query("SELECT Id FROM Contact WHERE Data_Source__c = 'Synthetic'"))
    if existing + count > MAX_PARTICIPANTS:
        return f"new enrollments: skipped (cap of {MAX_PARTICIPANTS} participants reached)"
    if count == 0:
        return "new enrollments: 0 today"

    sites = sf.query("SELECT Id, Site_State__c, Parent.Name FROM Campaign "
                     "WHERE Data_Source__c = 'Synthetic' AND ParentId != null")
    weights = [0.6 if s["Parent"]["Name"] == "Digital Skills" else 1.0 for s in sites]
    picks = rng.choices(sites, weights=weights, k=count)

    contacts = []
    for site in picks:
        first, last = fake.first_name(), fake.last_name()
        local = re.sub(r"[^a-z.]", "", f"{first}.{last}".lower())
        contacts.append({"FirstName": first, "LastName": last,
                         "Email": f"{local}.{uuid.uuid4().hex[:6]}@example.org",
                         "MailingState": site["Site_State__c"], "Data_Source__c": "Synthetic"})
    contact_ids = sf.insert("Contact", contacts)

    members, missing = [], 0
    for contact_id, site in zip(contact_ids, picks):
        cohort = "Evening" if rng.random() < 0.4 else "Daytime"
        no_date = rng.random() < 0.10  # planted QA issue
        missing += no_date
        members.append({"ContactId": contact_id, "CampaignId": site["Id"], "Status": "Enrolled",
                        "Cohort__c": cohort, "Enrollment_Date__c": None if no_date else TODAY.isoformat()})
        if not no_date:
            surveys.append(survey_row(contact_id, site["Id"], "pre", 0.0))
    sf.insert("CampaignMember", members)

    id_list = "','".join(contact_ids)
    households = {r["AccountId"] for r in sf.query(
        f"SELECT AccountId FROM Contact WHERE Id IN ('{id_list}')") if r["AccountId"]}
    sf.update("Account", [{"Id": a, "Data_Source__c": "Synthetic"} for a in households])
    return f"new enrollments: {count} ({missing} without a date)"


def finish_enrollments(sf, surveys):
    cutoff = (TODAY - timedelta(days=120)).isoformat()
    due = sf.query("SELECT Id, ContactId, CampaignId, Cohort__c FROM CampaignMember "
                   "WHERE Campaign.Data_Source__c = 'Synthetic' AND Status = 'Enrolled' "
                   f"AND Enrollment_Date__c <= {cutoff}")
    updates, completed = [], 0
    for m in due:
        evening = m["Cohort__c"] == "Evening"
        status = "Dropped" if rng.random() < (0.30 if evening else 0.20) else "Completed"
        updates.append({"Id": m["Id"], "Status": status})
        if status == "Completed":
            completed += 1
            surveys.append(survey_row(m["ContactId"], m["CampaignId"], "post", 0.5 if evening else 1.1))
    if updates:
        sf.update("CampaignMember", updates)
    return f"finished enrollments: {len(updates)} ({completed} completed)"


def advance_grants(sf):
    grants = sf.query(
        "SELECT Id, Name, Amount, npsp__Grant_Period_Start_Date__c, npsp__Grant_Period_End_Date__c "
        "FROM Opportunity WHERE Data_Source__c = 'Synthetic' AND RecordType.DeveloperName = 'Grant'")
    updates = []
    for g in grants:
        start = date.fromisoformat(g["npsp__Grant_Period_Start_Date__c"])
        end = date.fromisoformat(g["npsp__Grant_Period_End_Date__c"])
        if not start <= TODAY <= end:
            continue  # only active grants change
        elapsed = (TODAY - start).days / (end - start).days
        grant_rng = random.Random(g["Id"])  # same factor every day for the same grant
        spend_f = next((v for k, v in SPEND_FACTOR.items() if k in g["Name"]), grant_rng.uniform(0.92, 1.05))
        deliv_f = next((v for k, v in DELIVERABLE_FACTOR.items() if k in g["Name"]), grant_rng.uniform(0.95, 1.05))
        amount, target = g["Amount"], round(g["Amount"] / 2500)
        updates.append({"Id": g["Id"],
                        "Amount_Spent__c": round(min(amount, amount * elapsed * spend_f), 2),
                        "Deliverables_Completed__c": round(target * elapsed * deliv_f)})
    if updates:
        sf.update("Opportunity", updates)
    return f"active grants updated: {len(updates)}"


def append_surveys(rows):
    if not rows:
        return "survey responses added: 0"
    client = bigquery.Client(project=PROJECT)
    client.load_table_from_json(rows, SURVEY_TABLE, job_config=bigquery.LoadJobConfig(
        schema=[bigquery.SchemaField(n, t) for n, t in SURVEY_SCHEMA],
        write_disposition="WRITE_APPEND")).result()
    return f"survey responses added: {len(rows)}"


def main():
    sf = Salesforce()
    surveys = []
    for line in (new_enrollments(sf, surveys), finish_enrollments(sf, surveys),
                 advance_grants(sf), append_surveys(surveys)):
        print(line)


if __name__ == "__main__":
    main()
