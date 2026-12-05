"""Generate pre/post survey responses for synthetic enrollments and load them into BigQuery.
Planted: evening cohort improves about half as much as daytime (Outcomes pattern);
5 orphan responses whose participant isn't in the CRM (QA issue).
Re-running replaces the table."""
import random
import uuid
from datetime import date, timedelta
from google.cloud import bigquery
from sf_client import Salesforce

random.seed(11)
PROJECT = "the-quiet-joinery-portfolio"
TABLE = f"{PROJECT}.raw.survey_responses"
ORPHANS = 5
SCHEMA = [
    ("response_id", "STRING"), ("contact_id", "STRING"), ("campaign_id", "STRING"),
    ("survey_type", "STRING"), ("submitted_date", "DATE"), ("confidence", "INT64"),
    ("job_readiness", "INT64"), ("skills_self_rating", "INT64"), ("satisfaction", "INT64"),
    ("data_source", "STRING"),
]


def score(mean):
    """1-5 rating around a mean."""
    return max(1, min(5, round(random.gauss(mean, 0.8))))


def main():
    sf = Salesforce()
    today = date.today()
    members = sf.query(
        "SELECT ContactId, CampaignId, Status, Cohort__c, Enrollment_Date__c FROM CampaignMember "
        "WHERE Campaign.Data_Source__c = 'Synthetic' AND Enrollment_Date__c != null")

    rows = []

    def add(contact, campaign, kind, when, gain):
        base = 2.6 + gain
        rows.append({
            "response_id": str(uuid.UUID(int=random.getrandbits(128))),
            "contact_id": contact, "campaign_id": campaign, "survey_type": kind,
            "submitted_date": when.isoformat(),
            "confidence": score(base), "job_readiness": score(base), "skills_self_rating": score(base),
            "satisfaction": score(3.9) if kind == "post" else None,
            "data_source": "Synthetic",
        })

    for m in members:
        start = date.fromisoformat(m["Enrollment_Date__c"])
        add(m["ContactId"], m["CampaignId"], "pre", start, 0.0)
        if m["Status"] == "Completed":
            post_date = min(start + timedelta(days=random.randint(80, 110)), today)
            gain = 0.5 if m["Cohort__c"] == "Evening" else 1.1
            add(m["ContactId"], m["CampaignId"], "post", post_date, gain)

    for _ in range(ORPHANS):  # planted QA issue
        src = random.choice(rows)
        add(f"003ORPHAN{random.randint(100000, 999999)}", src["campaign_id"], "pre",
            date.fromisoformat(src["submitted_date"]), 0.0)

    client = bigquery.Client(project=PROJECT)
    config = bigquery.LoadJobConfig(
        schema=[bigquery.SchemaField(n, t) for n, t in SCHEMA],
        write_disposition="WRITE_TRUNCATE",
        time_partitioning=bigquery.TimePartitioning(
            type_=bigquery.TimePartitioningType.MONTH, field="submitted_date"),
        clustering_fields=["campaign_id"],
    )
    client.load_table_from_json(rows, TABLE, job_config=config).result()
    pre = sum(r["survey_type"] == "pre" for r in rows)
    print(f"Survey rows loaded: {len(rows)} (pre: {pre}, post: {len(rows) - pre}) -> {TABLE}")


if __name__ == "__main__":
    main()
