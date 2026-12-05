# Nonprofit Data Pipeline

> ⚠️ **All organisation, participant, grant and survey data in this project is SYNTHETIC.**
> "Lanternfield Workforce Collective" is a fictional nonprofit. Public data (BLS, USAspending) is real.

End-to-end data pipeline for a fictional workforce-development nonprofit with sites in
CA, MI, AZ, GA and SD: CRM + survey + public data → BigQuery → automated QA → dashboard.

Built by **The Quiet Joinery**.

## Questions the dashboard answers
1. **Reach**: Are we enrolling the participants we promised?
2. **Outcomes**: Do participants' survey scores improve?
3. **Grant performance**: Are grants on pace for spending and deliverables?
4. **Need context**: How do local unemployment and federal funding compare across sites?

## Architecture
```mermaid
flowchart TD
    GEN["Synthetic data generator"] --> SF["Salesforce NPSP"]
    GEN --> SV["Survey responses"]
    PUB["Public data: BLS, USAspending"]
    SF --> ING["Python ingest · GitHub Actions"]
    SV --> ING
    PUB --> ING
    ING --> BQ["BigQuery: raw → staging → marts"]
    BQ --> QA["QA: Dataform + Dataplex → AI summary email"]
    BQ --> DASH["Dashboard"]
```

## Tech stack
Python · Salesforce NPSP · BigQuery · Dataform · Dataplex · GitHub Actions (keyless auth via Workload Identity Federation)

## Status
🚧 In progress
