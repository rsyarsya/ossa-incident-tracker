import json
import os
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

from flask import Blueprint, request

from .service_auth import AUTH_HEADER, sign_request
from .tasks import TaskError


class IncidentService:
    def __init__(self, database, read_incident, mutate_incident):
        self.database = database
        self.read_incident = read_incident
        self.mutate_incident = mutate_incident

    @staticmethod
    def lock(cursor, identifier):
        cursor.execute(
            "INSERT INTO incident_operations (incident_id) VALUES (%s) "
            "ON DUPLICATE KEY UPDATE incident_id = incident_id",
            (identifier,),
        )
        cursor.execute(
            "SELECT * FROM incident_operations WHERE incident_id = %s FOR UPDATE", (identifier,),
        )
        return cursor.fetchone()

    def guard_task(self, cursor, identifier):
        state = self.lock(cursor, identifier)["state"]
        if state in {"deleted", "deleting"}:
            raise TaskError(404, "incident_not_found")
        if state != "open":
            return state
        incident = self.read_incident(identifier)
        if incident is None:
            raise TaskError(404, "incident_not_found")
        return incident["status"]

    def operate(self, action, identifier, fields):
        if action == "resolve":
            fields = validate_resolve(fields)
        pending, terminal = ("closing", "closed") if action == "resolve" else ("deleting", "deleted")

        current = None
        with self.database.cursor(write=True) as cursor:
            operation = self.lock(cursor, identifier)
            state = operation["state"]
            if state == pending:
                operation_id = operation["operation_id"]
                fields = json.loads(operation["payload"])
            else:
                if state == "deleted" and action == "delete":
                    return 204, None
                if state in {"closing", "deleting"}:
                    raise TaskError(409, "incident_operation_in_progress")
                incident = self.read_incident(identifier)
                if incident is None:
                    raise TaskError(404, "incident_not_found")
                current = incident
                if action == "resolve":
                    if incident["status"] == "resolved":
                        return 200, incident
                    if incident["status"] != "investigating":
                        raise TaskError(409, "incident_must_be_investigating")
                    cursor.execute(
                        "SELECT id, title, status FROM tasks WHERE incident_id = %s AND "
                        "archived_at IS NULL AND status IN ('open', 'in_progress') ORDER BY created_at, id",
                        (identifier,),
                    )
                    if blockers := cursor.fetchall():
                        return 409, {"code": "open_tasks", "openTasks": list(blockers)}
                else:
                    cursor.execute("SELECT id FROM tasks WHERE incident_id = %s LIMIT 1", (identifier,))
                    if cursor.fetchone():
                        return 409, {"code": "incident_has_tasks"}
                operation_id = str(uuid4())
                cursor.execute(
                    "UPDATE incident_operations SET state=%s, operation_id=%s, payload=%s "
                    "WHERE incident_id=%s",
                    (pending, operation_id, json.dumps(fields), identifier),
                )

        if current is None:
            current = self.read_incident(identifier)
        if action == "resolve" and (current is None or current["status"] != "resolved"):
            current = self.mutate_incident("PATCH", identifier, fields)
            if not current or current.get("status") != "resolved":
                raise TaskError(503, "incident_resolution_unconfirmed")
        elif action == "delete" and current is not None:
            self.mutate_incident("DELETE", identifier, None)

        with self.database.cursor(write=True) as cursor:
            cursor.execute(
                "UPDATE incident_operations SET state=%s WHERE incident_id=%s "
                "AND operation_id=%s AND state=%s",
                (terminal, identifier, operation_id, pending),
            )
        return (200, current) if action == "resolve" else (204, None)


def validate_resolve(fields):
    if not isinstance(fields, dict) or fields.get("status") != "resolved":
        raise TaskError(400, "invalid_incident_fields")
    if fields.keys() - {"status", "severity", "assignee"}:
        raise TaskError(400, "invalid_incident_fields")
    if "severity" in fields and fields["severity"] not in ("low", "medium", "high"):
        raise TaskError(400, "invalid_incident_fields")
    if "assignee" in fields and fields["assignee"] is not None:
        if not isinstance(fields["assignee"], str) or not 1 <= len(fields["assignee"].strip()) <= 120:
            raise TaskError(400, "invalid_incident_fields")
        fields = {**fields, "assignee": fields["assignee"].strip()}
    return fields


def incident_routes(service, authorize):
    routes = Blueprint("incident_operations", __name__, url_prefix="/incidents/<uuid:incident_id>")

    @routes.before_request
    def check_actor():
        if authorize() is None:
            raise TaskError(403, "task_access_denied")

    @routes.post("/resolve")
    def resolve(incident_id):
        status, result = service.operate("resolve", str(incident_id), request.get_json(silent=True))
        return result, status

    @routes.delete("")
    def delete(incident_id):
        status, result = service.operate("delete", str(incident_id), None)
        return ("", status) if result is None else (result, status)

    return routes


class TrackC:
    def __init__(self, url, key):
        self.url = url.rstrip("/")
        self.key = key

    def read(self, identifier):
        return self._call("GET", f"/incidents/{identifier}", None)

    def mutate(self, method, identifier, fields):
        return self._call(method, f"/internal/incidents/{identifier}", fields)

    def _call(self, method, path, fields):
        import boto3
        from botocore.auth import SigV4Auth
        from botocore.awsrequest import AWSRequest
        from botocore.exceptions import BotoCoreError

        data = json.dumps(fields, separators=(",", ":")).encode() if fields is not None else b""
        headers = {"Content-Type": "application/json"}
        if method != "GET":
            headers[AUTH_HEADER] = sign_request(self.key, method, path, data, "track-a", "")
        url = self.url + path
        try:
            credentials = boto3.Session().get_credentials()
            if credentials is None:
                raise TaskError(503, "track_c_unavailable")
            signed = AWSRequest(method=method, url=url, data=data, headers=headers)
            SigV4Auth(credentials.get_frozen_credentials(), "lambda", "us-east-1").add_auth(signed)
            with urlopen(Request(url, data=data or None, headers=dict(signed.headers), method=method), timeout=4) as response:
                return json.loads(response.read()) if response.status != 204 else None
        except HTTPError as error:
            if error.code == 404 and method in {"GET", "DELETE"}:
                return None
            raise TaskError(503, "track_c_update_unconfirmed") from error
        except (BotoCoreError, OSError, ValueError) as error:
            raise TaskError(503, "track_c_unavailable") from error
