"""Small Salesforce REST helper for the generator (client credentials login)."""
import os
import requests

API_VERSION = "v60.0"


class Salesforce:
    def __init__(self):
        domain = os.environ["SF_DOMAIN"]
        resp = requests.post(
            f"https://{domain}/services/oauth2/token",
            data={
                "grant_type": "client_credentials",
                "client_id": os.environ["SF_CLIENT_ID"],
                "client_secret": os.environ["SF_CLIENT_SECRET"],
            },
            timeout=30,
        )
        token = resp.json()
        if "access_token" not in token:
            raise SystemExit(f"Salesforce login failed: {token}")
        self.domain = domain
        self.base = f"https://{domain}/services/data/{API_VERSION}"
        self.session = requests.Session()
        self.session.headers["Authorization"] = f"Bearer {token['access_token']}"

    def _check(self, resp):
        if resp.status_code >= 400:
            raise SystemExit(f"Salesforce error {resp.status_code}: {resp.text}")
        return resp.json()

    def query(self, soql):
        """Run a SOQL query and return every row (follows pagination)."""
        data = self._check(self.session.get(f"{self.base}/query", params={"q": soql}, timeout=60))
        rows = data["records"]
        while not data["done"]:
            data = self._check(self.session.get(f"https://{self.domain}{data['nextRecordsUrl']}", timeout=60))
            rows += data["records"]
        return rows

    def insert(self, sobject, records):
        """Create records in batches of 200. Returns the new Ids in order."""
        ids = []
        for i in range(0, len(records), 200):
            batch = [{"attributes": {"type": sobject}, **r} for r in records[i:i + 200]]
            results = self._check(self.session.post(
                f"{self.base}/composite/sobjects",
                json={"allOrNone": True, "records": batch},
                timeout=120,
            ))
            for result in results:
                if not result["success"]:
                    raise SystemExit(f"Insert into {sobject} failed: {result['errors']}")
                ids.append(result["id"])


    def update(self, sobject, records):
        """Update records (each dict needs an 'Id') in batches of 200."""
        for i in range(0, len(records), 200):
            batch = [{"attributes": {"type": sobject}, **r} for r in records[i:i + 200]]
            results = self._check(self.session.patch(
                f"{self.base}/composite/sobjects",
                json={"allOrNone": True, "records": batch},
                timeout=120,
            ))
            for result in results:
                if not result["success"]:
                    raise SystemExit(f"Update of {sobject} failed: {result['errors']}")
        return ids
