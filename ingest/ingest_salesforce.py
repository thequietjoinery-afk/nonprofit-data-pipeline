"""Copy synthetic Salesforce records into BigQuery raw tables.
For each object: full extract -> load into raw._load_<table> -> MERGE into raw.<table>
(insert new, update changed, delete records removed in Salesforce)."""
import re
from datetime import datetime, timezone
from google.cloud import bigquery
from sf_client import Salesforce

PROJECT = "the-quiet-joinery-portfolio"
DATASET = f"{PROJECT}.raw"

# table: (Salesforce object, filter, [(field, BigQuery type)])
OBJECTS = {
    "sf_campaign": ("Campaign", "Data_Source__c = 'Synthetic'", [
        ("Id", "STRING"), ("Name", "STRING"), ("ParentId", "STRING"), ("Status", "STRING"),
        ("StartDate", "DATE"), ("Site_State__c", "STRING"), ("Enrollment_Target__c", "INT64"),
        ("LastModifiedDate", "TIMESTAMP")]),
    "sf_campaign_member": ("CampaignMember", "Campaign.Data_Source__c = 'Synthetic'", [
        ("Id", "STRING"), ("CampaignId", "STRING"), ("ContactId", "STRING"), ("Status", "STRING"),
        ("Cohort__c", "STRING"), ("Enrollment_Date__c", "DATE"), ("CreatedDate", "TIMESTAMP"),
        ("LastModifiedDate", "TIMESTAMP")]),
    "sf_contact": ("Contact", "Data_Source__c = 'Synthetic'", [
        ("Id", "STRING"), ("FirstName", "STRING"), ("LastName", "STRING"), ("Email", "STRING"),
        ("MailingState", "STRING"), ("AccountId", "STRING"), ("CreatedDate", "TIMESTAMP"),
        ("LastModifiedDate", "TIMESTAMP")]),
    "sf_account": ("Account", "Data_Source__c = 'Synthetic'", [
        ("Id", "STRING"), ("Name", "STRING"), ("RecordType.DeveloperName", "STRING"),
        ("LastModifiedDate", "TIMESTAMP")]),
    "sf_opportunity": ("Opportunity", "Data_Source__c = 'Synthetic'", [
        ("Id", "STRING"), ("Name", "STRING"), ("AccountId", "STRING"), ("CampaignId", "STRING"),
        ("StageName", "STRING"), ("Amount", "NUMERIC"), ("CloseDate", "DATE"),
        ("npsp__Grant_Period_Start_Date__c", "DATE"), ("npsp__Grant_Period_End_Date__c", "DATE"),
        ("Amount_Spent__c", "NUMERIC"), ("Deliverables_Target__c", "INT64"),
        ("Deliverables_Completed__c", "INT64"), ("RecordType.DeveloperName", "STRING"),
        ("LastModifiedDate", "TIMESTAMP")]),
}


def col(field):
    """Salesforce field -> snake_case column, e.g. Site_State__c -> site_state."""
    name = field.replace("npsp__", "").replace("__c", "").replace(".", "_")
    name = re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()
    return re.sub(r"_+", "_", name)


def get(record, field):
    """Read a value, following dotted paths like RecordType.DeveloperName."""
    for part in field.split("."):
        record = record.get(part) if isinstance(record, dict) else None
    return record


def convert(value, bq_type):
    if value is None:
        return None
    if bq_type == "TIMESTAMP":
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%S.%f%z").isoformat()
    if bq_type == "INT64":
        return int(value)
    if bq_type == "NUMERIC":
        return str(value)
    return value


def sync(client, sf, table, sobject, where, fields):
    soql = f"SELECT {', '.join(f for f, _ in fields)} FROM {sobject} WHERE {where}"
    now = datetime.now(timezone.utc).isoformat()
    rows = [{**{col(f): convert(get(r, f), t) for f, t in fields}, "_ingested_at": now}
            for r in sf.query(soql)]
    schema = [bigquery.SchemaField(col(f), t) for f, t in fields]
    schema.append(bigquery.SchemaField("_ingested_at", "TIMESTAMP"))
    names = [s.name for s in schema]

    load, target = f"{DATASET}._load_{table}", f"{DATASET}.{table}"
    client.load_table_from_json(rows, load, job_config=bigquery.LoadJobConfig(
        schema=schema, write_disposition="WRITE_TRUNCATE")).result()

    client.query(f"""
        CREATE TABLE IF NOT EXISTS `{target}`
        PARTITION BY DATE(last_modified_date) CLUSTER BY id
        AS SELECT * FROM `{load}` WHERE FALSE""").result()

    merge = client.query(f"""
        MERGE `{target}` T USING `{load}` S ON T.id = S.id
        WHEN MATCHED AND T.last_modified_date != S.last_modified_date THEN
          UPDATE SET {', '.join(f'{n} = S.{n}' for n in names)}
        WHEN NOT MATCHED THEN INSERT ROW
        WHEN NOT MATCHED BY SOURCE THEN DELETE""")
    merge.result()
    print(f"{table}: {len(rows)} extracted, {merge.num_dml_affected_rows} rows changed")


def main():
    sf = Salesforce()
    client = bigquery.Client(project=PROJECT)
    for table, (sobject, where, fields) in OBJECTS.items():
        sync(client, sf, table, sobject, where, fields)


if __name__ == "__main__":
    main()
