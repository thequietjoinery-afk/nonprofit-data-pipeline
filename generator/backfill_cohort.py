"""Give every synthetic enrollment without a cohort a Daytime/Evening value.
Dropped enrollments are more likely Evening (keeps the planted pattern). Safe to re-run."""
import random
from sf_client import Salesforce

random.seed(13)


def main():
    sf = Salesforce()
    members = sf.query("SELECT Id, Status FROM CampaignMember "
                       "WHERE Campaign.Data_Source__c = 'Synthetic' AND Cohort__c = null")
    updates = []
    for m in members:
        p_evening = 0.5 if m["Status"] == "Dropped" else 0.37
        updates.append({"Id": m["Id"], "Cohort__c": "Evening" if random.random() < p_evening else "Daytime"})
    if updates:
        sf.update("CampaignMember", updates)
    print(f"Cohorts filled: {len(updates)}")


if __name__ == "__main__":
    main()
