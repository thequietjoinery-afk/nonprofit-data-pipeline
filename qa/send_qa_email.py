"""Email the latest data-quality results (qa.qa_results) as a PASS/FAIL table."""
import os
import smtplib
from email.message import EmailMessage
from html import escape
from google.cloud import bigquery

PROJECT = "the-quiet-joinery-portfolio"
SENDER = "thequietjoinery@gmail.com"
RECIPIENTS = os.environ.get("QA_EMAIL_TO", SENDER)

QUERY = f"""
SELECT check_name, category, description, failing_rows, status, examples, checked_at
FROM `{PROJECT}.qa.qa_results`
WHERE checked_at = (SELECT MAX(checked_at) FROM `{PROJECT}.qa.qa_results`)
ORDER BY status = 'PASS', failing_rows DESC, check_name
"""


def main():
    rows = list(bigquery.Client(project=PROJECT).query(QUERY).result())
    if not rows:
        raise SystemExit("No QA results found - has the Dataform workflow run?")

    fails = [r for r in rows if r.status == "FAIL"]
    checked = rows[0].checked_at.strftime("%Y-%m-%d %H:%M UTC")
    headline = (f"{len(fails)} of {len(rows)} checks failing" if fails
                else f"All {len(rows)} checks passed")
    subject = f"[QA] {headline} - Lanternfield pipeline (synthetic data)"

    # Plain-text version (for email apps that don't show HTML)
    text = [f"Data-quality results checked at {checked}", headline, ""]
    for r in rows:
        text.append(f"{r.status:4}  {r.check_name}: {r.failing_rows} rows - {r.description}")

    # HTML version
    table_rows = "".join(
        f"<tr><td style='color:{'#A32D2D' if r.status == 'FAIL' else '#3B6D11'};font-weight:bold'>{r.status}</td>"
        f"<td>{escape(r.check_name)}</td><td>{escape(r.category)}</td>"
        f"<td style='text-align:right'>{r.failing_rows}</td>"
        f"<td>{escape(r.description)}</td><td>{escape(r.examples or '')}</td></tr>"
        for r in rows
    )
    html = f"""
    <p><b>{escape(headline)}</b><br>Checked at {checked}. All data in this pipeline is synthetic.</p>
    <table border="1" cellpadding="6" cellspacing="0" style="border-collapse:collapse;font-family:Arial;font-size:13px">
      <tr style="background:#eee"><th>Status</th><th>Check</th><th>Category</th><th>Rows</th><th>What it means</th><th>Examples</th></tr>
      {table_rows}
    </table>
    <p style="font-size:12px;color:#666">Source: BigQuery table qa.qa_results (built by Dataform).</p>
    """

    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = subject, SENDER, RECIPIENTS
    msg.set_content("\n".join(text))
    msg.add_alternative(html, subtype="html")

    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as smtp:
        smtp.login(SENDER, os.environ["GMAIL_APP_PASSWORD"].replace(" ", ""))
        smtp.send_message(msg)
    print(f"Sent: {subject}")


if __name__ == "__main__":
    main()
