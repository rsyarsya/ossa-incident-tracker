from fastapi import FastAPI, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from handler import RequestError, apply_triage, canonical_incident_id, new_incident, validate_triage
from track_b.db import INSERT_INCIDENT, transaction

app = FastAPI(title="OSSA Incident API")


@app.exception_handler(RequestError)
async def incident_error(request, error):
    return JSONResponse({"error": str(error)}, status_code=error.status)


@app.exception_handler(RequestValidationError)
async def invalid_request(request, error):
    return JSONResponse({"error": "Expected a JSON object"}, status_code=400)


def require_incident_id(identifier):
    canonical_id = canonical_incident_id(identifier)
    if canonical_id is None:
        raise RequestError(404, "Incident not found")
    return canonical_id


@app.get("/incidents")
def list_incidents():
    with transaction() as cursor:
        cursor.execute("SELECT * FROM incidents ORDER BY id")
        return {"items": cursor.fetchall()}


@app.post("/incidents", status_code=201)
def create_incident(fields: dict):
    incident = new_incident(fields)
    with transaction() as cursor:
        cursor.execute(INSERT_INCIDENT, incident)
    return incident


@app.patch("/incidents/{identifier}")
def patch_incident(identifier: str, fields: dict):
    identifier = require_incident_id(identifier)
    validate_triage(fields)
    with transaction() as cursor:
        cursor.execute("SELECT * FROM incidents WHERE id = %s FOR UPDATE", (identifier,))
        original = cursor.fetchone()
        if original is None:
            raise RequestError(404, "Incident not found")
        updated = apply_triage(original, fields)
        if original != updated:
            cursor.execute(
                "UPDATE incidents SET severity = %(severity)s, assignee = %(assignee)s, "
                "status = %(status)s, updatedAt = %(updatedAt)s WHERE id = %(id)s", updated,
            )
    return updated


@app.delete("/incidents/{identifier}", status_code=204)
def delete_incident(identifier: str):
    identifier = require_incident_id(identifier)
    with transaction() as cursor:
        cursor.execute("DELETE FROM incidents WHERE id = %s", (identifier,))
        if cursor.rowcount == 0:
            raise RequestError(404, "Incident not found")
    return Response(status_code=204)
