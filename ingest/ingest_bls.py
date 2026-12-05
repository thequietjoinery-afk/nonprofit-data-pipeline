"""Load monthly unemployment data from the BLS API (v2) into BigQuery raw.bls_unemployment.
Site states (LAUS, seasonally adjusted) + the US national rate as a benchmark.
BLS revises recent months, so MERGE updates values that changed."""
import os
from datetime import date, datetime, timezone
import requests
from google.cloud import bigquery

PROJECT = "the-quiet-joinery-portfolio"
TABLE = f"{PROJECT}.raw.bls_unemployment"
LOAD = f"{PROJECT}.raw._load_bls_unemployment"
STATES = {"CA": "06", "MI": "26", "AZ": "04", "GA": "13", "SD": "46"}  # state FIPS codes
MEASURES = {"03": "unemployment_rate", "04": "unemployed", "06": "labor_force"}
NATIONAL = {"LNS14000000": ("US", "unemployment_rate")}  # national rate (CPS)
START_YEAR = 2023  # one year before the programs start, for context
SCHEMA = [
    ("series_id", "STRING"), ("state", "STRING"), ("measure", "STRING"),
    ("period_date", "DATE"), ("value", "FLOAT64"), ("is_preliminary", "BOOL"),
    ("_ingested_at", "TIMESTAMP"),
]


def series_map():
    """BLS series id -> (state, measure). LAUS id = LASST + FIPS + 11 zeros + measure code."""
    ids = {f"LASST{fips}00000000000{code}": (state, name)
           for state, fips in STATES.items() for code, name in MEASURES.items()}
    ids.update(NATIONAL)
    return ids


def fetch(series_ids):
    resp = requests.post("https://api.bls.gov/publicAPI/v2/timeseries/data/", json={
        "seriesid": series_ids, "startyear": str(START_YEAR), "endyear": str(date.today().year),
        "registrationkey": os.environ["BLS_API_KEY"],
    }, timeout=60)
    resp.raise_for_status()
    body = resp.json()
    if body.get("status") != "REQUEST_SUCCEEDED":
        raise SystemExit(f"BLS API error: {body.get('message')}")
    return body["Results"]["series"]


def main():
    ids = series_map()
    now = datetime.now(timezone.utc).isoformat()
    rows = []
    for series in fetch(list(ids)):
        state, measure = ids[series["seriesID"]]
        for d in series["data"]:
            if d["period"] == "M13":  # annual average - skip
                continue
            try:
                value = float(d["value"])
            except ValueError:  # BLS uses "-" when a value is missing
                continue
            rows.append({
                "series_id": series["seriesID"], "state": state, "measure": measure,
                "period_date": f"{d['year']}-{d['period'][1:]}-01", "value": value,
                "is_preliminary": any(f and f.get("code") == "P" for f in d.get("footnotes", [])),
                "_ingested_at": now,
            })

    client = bigquery.Client(project=PROJECT)
    client.load_table_from_json(rows, LOAD, job_config=bigquery.LoadJobConfig(
        schema=[bigquery.SchemaField(n, t) for n, t in SCHEMA],
        write_disposition="WRITE_TRUNCATE")).result()
    client.query(f"""
        CREATE TABLE IF NOT EXISTS `{TABLE}`
        PARTITION BY DATE_TRUNC(period_date, MONTH) CLUSTER BY state
        AS SELECT * FROM `{LOAD}` WHERE FALSE""").result()
    merge = client.query(f"""
        MERGE `{TABLE}` T USING `{LOAD}` S
        ON T.series_id = S.series_id AND T.period_date = S.period_date
        WHEN MATCHED AND (T.value != S.value OR T.is_preliminary != S.is_preliminary) THEN
          UPDATE SET value = S.value, is_preliminary = S.is_preliminary, _ingested_at = S._ingested_at
        WHEN NOT MATCHED THEN INSERT ROW""")
    merge.result()
    print(f"bls_unemployment: {len(rows)} rows fetched, {merge.num_dml_affected_rows} rows changed")


if __name__ == "__main__":
    main()
