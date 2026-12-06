// Declare the raw tables loaded by the ingest jobs, so models can ref() them.
const rawTables = [
  "sf_campaign", "sf_campaign_member", "sf_contact", "sf_account", "sf_opportunity",
  "survey_responses", "bls_unemployment", "usaspending_workforce_grants",
];
rawTables.forEach((name) => declare({ schema: "raw", name }));
