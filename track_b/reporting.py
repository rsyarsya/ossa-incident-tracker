import json
import os
from http.client import HTTPException as HTTPProtocolError
from urllib.request import urlopen

from fastapi import FastAPI, HTTPException

from handler import SEVERITIES, STATUSES

OPEN_STATUSES = {"new", "investigating"}
DEFAULT_INCIDENT_URL = "http://api:8000/incidents"

app = FastAPI(title="OSSA Triage Reporting")


def summarize(incidents):
    if not isinstance(incidents, list):
        raise ValueError("Expected a list of incidents")

    by_severity = dict.fromkeys(("unassessed", *sorted(SEVERITIES)), 0)
    for incident in incidents:
        status = incident["status"]
        severity = incident["severity"]
        if status not in STATUSES or severity not in by_severity:
            raise ValueError("Invalid incident status or severity")
        if status in OPEN_STATUSES:
            by_severity[severity] += 1
    return {"totalOpen": sum(by_severity.values()), "bySeverity": by_severity}


@app.get("/reports/triage")
def get_triage_report():
    url = os.getenv("OSSA_INCIDENT_API_URL", DEFAULT_INCIDENT_URL)
    try:
        with urlopen(url, timeout=3) as response:
            if response.status != 200:
                raise ValueError("Unexpected Incident API response")
            incidents = json.load(response)["items"]
        return summarize(incidents)
    except (OSError, HTTPProtocolError, KeyError, TypeError, ValueError) as error:
        raise HTTPException(status_code=503, detail="Incident API unavailable") from error
