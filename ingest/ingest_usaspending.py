"""Load federal workforce grant funding (WIOA Adult, Youth, Dislocated Worker) per site state
and fiscal year from the USAspending API into BigQuery raw.usaspending_workforce_grants.
The current fiscal year keeps growing, so MERGE updates amounts that changed."""
from datetime import date, datetime, timezone
import requests
from google.cloud import bigquery

PROJECT = "the-quiet-joinery-portfolio"
TABLE = f"{PROJECT}.raw.usaspending_workforce_grants"
LOAD = f"{PROJECT}.raw._load_usaspending_workforce_grants"
STATES = ["CA", "MI", "AZ", "GA", "SD"]
PROGRAMS = ["17.258", "17.259", "17.278"]  # WIOA Adult, Youth, Dislocated Worker
GRANT_TYPES = ["02", "03", "04", "05"]     # grant award types
FIRST_FY = 2024
SCHEMA = [
    ("fiscal_year", "INT64"), ("state", "STRING"), ("state_name", "STRING"),
    ("program_numbers", "STRING"), ("amount", "FLOAT64"), ("population", "INT64"),
    ("per_capita", "FLOAT64"), ("_ingested_at", "TIMESTAMP"),
]


def current_fiscal_year(today):
    return today.year + 1 if today.month >= 10 else today.year  # federal FY starts Oct 1


def fetch(fy):
    body = {
        "scope": "recipient_location", "geo_layer": "state", "geo_layer_filters": STATES,
        "filters": {
            "time_period": [{"start_date": f"{fy - 1}-10-01", "end_date": f"{fy}-09-30"}],
            "award_type_codes": GRANT_TYPES, "program_numbers": PROGRAMS,
        },
    }
    resp = requests.post("https://api.usaspending.gov/api/v2/search/spending_by_geography/",
                         json=body, timeout=120)
    if resp.status_code >= 400:
        raise SystemExit(f"USAspending error {resp.status_code}: {resp.text}")
    return resp.json()["results"]


def main():
    now = datetime.now(timezone.utc).isoformat()
    rows = []
    for fy in range(FIRST_FY, current_fiscal_year(date.today()) + 1):
        for r in fetch(fy):
            rows.append({
                "fiscal_year": fy, "state": r["shape_code"], "state_name": r["display_name"],
                "program_numbers": ",".join(PROGRAMS), "amount": r["aggregated_amount"],
                "population": r["population"], "per_capita": r["per_capita"], "_ingested_at": now,
            })

    client = bigquery.Client(project=PROJECT)
    client.load_table_from_json(rows, LOAD, job_config=bigquery.LoadJobConfig(
        schema=[bigquery.SchemaField(n, t) for n, t in SCHEMA],
        write_disposition="WRITE_TRUNCATE")).result()
    client.query(f"""
        CREATE TABLE IF NOT EXISTS `{TABLE}`
        PARTITION BY RANGE_BUCKET(fiscal_year, GENERATE_ARRAY(2020, 2031, 1)) CLUSTER BY state
        AS SELECT * FROM `{LOAD}` WHERE FALSE""").result()
    merge = client.query(f"""
        MERGE `{TABLE}` T USING `{LOAD}` S
        ON T.fiscal_year = S.fiscal_year AND T.state = S.state
        WHEN MATCHED AND T.amount != S.amount THEN
          UPDATE SET amount = S.amount, population = S.population,
                     per_capita = S.per_capita, _ingested_at = S._ingested_at
        WHEN NOT MATCHED THEN INSERT ROW""")
    merge.result()
    print(f"usaspending_workforce_grants: {len(rows)} rows fetched, {merge.num_dml_affected_rows} rows changed")


if __name__ == "__main__":
    main()
