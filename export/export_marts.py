"""Export the marts and the latest QA results to JSON files in docs/data/,
which the public dashboard (GitHub Pages) reads. No participant-level data is exported."""
import json
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from google.cloud import bigquery

PROJECT = "the-quiet-joinery-portfolio"
OUT = Path(__file__).resolve().parent.parent / "docs" / "data"

QUERIES = {
    "sites": "SELECT program, state, site_name, enrollment_target FROM `{p}.staging.stg_sites` ORDER BY program, state",
    "reach": "SELECT * FROM `{p}.marts.mart_reach` ORDER BY program, state, cohort, enrollment_month",
    "outcomes": "SELECT * FROM `{p}.marts.mart_outcomes` ORDER BY program, state, cohort, enrollment_month",
    "grants": "SELECT * FROM `{p}.marts.mart_grant_performance` ORDER BY start_date, grant_name",
    "need_context": "SELECT * FROM `{p}.marts.mart_need_context` ORDER BY state, period_date",
    "qa": """SELECT check_name, category, description, failing_rows, status, checked_at
             FROM `{p}.qa.qa_results`
             WHERE checked_at = (SELECT MAX(checked_at) FROM `{p}.qa.qa_results`)
             ORDER BY status = 'PASS', failing_rows DESC""",
}


def to_json(value):
    """Decimals (NUMERIC columns) become numbers; dates and timestamps become text."""
    return float(value) if isinstance(value, Decimal) else str(value)


def main():
    client = bigquery.Client(project=PROJECT)
    OUT.mkdir(parents=True, exist_ok=True)
    for name, sql in QUERIES.items():
        rows = [dict(r) for r in client.query(sql.format(p=PROJECT)).result()]
        (OUT / f"{name}.json").write_text(json.dumps(rows, default=to_json, indent=1))
        print(f"{name}.json: {len(rows)} rows")
    meta = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "note": "Lanternfield Workforce Collective is fictional; its program, participant, grant and "
                "survey data are synthetic. BLS unemployment and USAspending grants are real public data.",
    }
    (OUT / "meta.json").write_text(json.dumps(meta, indent=1))


if __name__ == "__main__":
    main()
