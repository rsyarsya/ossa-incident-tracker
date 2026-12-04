import base64
import binascii
import json
import logging
import os
from datetime import datetime, timezone
from uuid import UUID, uuid4


DEPARTMENTS = {"finance", "hr", "it", "operations"}
CATEGORIES = {"phishing", "suspicious_login", "malware", "data_exposure", "other"}
SEVERITIES = {"low", "medium", "high"}
STATUSES = ("new", "investigating", "resolved")
REPORT_FIELDS = {"title", "description", "department", "category"}
TRIAGE_FIELDS = {"severity", "assignee", "status"}


class RequestError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def response(status, payload=None):
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json"},
        "body": "" if payload is None else json.dumps(payload),
    }


def utc_now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def s3_error_code(error):
    return getattr(error, "response", {}).get("Error", {}).get("Code")


def read_incidents(s3, bucket):
    items = []
    pages = s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix="incidents/")
    for page in pages:
        for obj in page.get("Contents", []):
            key = obj["Key"]
            if not key.endswith(".json"):
                continue
            try:
                result = s3.get_object(Bucket=bucket, Key=key)
            except Exception as error:
                # A concurrent DELETE can remove an object after the list operation.
                if s3_error_code(error) == "NoSuchKey":
                    continue
                raise
            with result["Body"] as stream:
                items.append(json.load(stream))
    return items


def request_body(event):
    body = event.get("body") or ""
    if not isinstance(body, str):
        raise RequestError(400, "Invalid request body")
    try:
        return base64.b64decode(body, validate=True) if event.get("isBase64Encoded") else body.encode()
    except (ValueError, binascii.Error) as error:
        raise RequestError(400, "Invalid request body") from error


def request_fields(event):
    try:
        fields = json.loads(request_body(event))
    except (ValueError, binascii.Error, RecursionError) as error:
        raise RequestError(400, "Invalid JSON body") from error
    if not isinstance(fields, dict):
        raise RequestError(400, "Expected a JSON object")
    return fields


def text_field(fields, name):
    value = fields[name]
    if not isinstance(value, str) or not value.strip():
        raise RequestError(400, f"{name} must be a nonempty string")
    return value.strip()


def check_choice(fields, name, choices):
    value = fields[name]
    if not isinstance(value, str) or value not in choices:
        raise RequestError(400, f"Invalid {name}")


def save_incident(s3, bucket, key, incident, **condition):
    s3.put_object(
        Bucket=bucket, Key=key, Body=json.dumps(incident).encode("utf-8"),
        ContentType="application/json", **condition,
    )


def new_incident(fields):
    if fields.keys() != REPORT_FIELDS:
        raise RequestError(400, "Expected title, description, department, and category")
    check_choice(fields, "department", DEPARTMENTS)
    check_choice(fields, "category", CATEGORIES)
    now = utc_now()
    return {
        **fields, "title": text_field(fields, "title"),
        "description": text_field(fields, "description"),
        "id": str(uuid4()), "severity": "unassessed", "status": "new",
        "assignee": None, "createdAt": now, "updatedAt": now,
    }


def create_incident(s3, bucket, fields):
    incident = new_incident(fields)
    save_incident(s3, bucket, f"incidents/{incident['id']}.json", incident, IfNoneMatch="*")
    return response(201, incident)


def validate_triage(fields):
    if not fields or not fields.keys() <= TRIAGE_FIELDS:
        raise RequestError(400, "Expected severity, assignee, or status")
    if "severity" in fields:
        check_choice(fields, "severity", SEVERITIES)
    if "assignee" in fields and fields["assignee"] is not None:
        fields["assignee"] = text_field(fields, "assignee")
    if "status" in fields:
        check_choice(fields, "status", STATUSES)


def apply_triage(incident, fields):
    if "status" in fields:
        step = STATUSES.index(fields["status"]) - STATUSES.index(incident["status"])
        if step not in (0, 1):
            raise RequestError(409, "Status must advance one step at a time")
    if any(incident.get(name) != value for name, value in fields.items()):
        return {**incident, **fields, "updatedAt": utc_now()}
    return incident


def patch_incident(s3, bucket, key, fields):
    validate_triage(fields)
    stored = s3.get_object(Bucket=bucket, Key=key)
    with stored["Body"] as stream:
        original = json.load(stream)
    incident = apply_triage(original, fields)
    if incident != original:
        save_incident(s3, bucket, key, incident, IfMatch=stored["ETag"])
    return response(200, incident)


def canonical_incident_id(identifier):
    try:
        canonical_id = str(UUID(identifier))
    except ValueError:
        return None
    if canonical_id != identifier.lower():
        return None
    return canonical_id


def incident_key(path):
    identifier = canonical_incident_id(path.removeprefix("/incidents/"))
    return f"incidents/{identifier}.json" if identifier is not None else None


def lambda_handler(event, context, *, s3=None):
    path = event.get("rawPath", "")
    method = event.get("requestContext", {}).get("http", {}).get("method")
    internal = path.startswith("/internal/incidents/")
    guarded = os.environ.get("OSSA_TRACK_A_GUARD") == "1"
    collection = path == "/incidents" and method in ("GET", "POST")
    key = None
    if internal and guarded and method in ("PATCH", "DELETE"):
        key = incident_key(path.removeprefix("/internal"))
    elif path.startswith("/incidents/") and method in ("GET", "PATCH", "DELETE"):
        key = incident_key(path)
    if not collection and key is None:
        return response(404, {"error": "Route not found"})
    try:
        if internal:
            from track_a.service_auth import AUTH_HEADER, verify_request

            headers = event.get("headers", {})
            actor = verify_request(
                os.environ.get("OSSA_TRACK_A_INCIDENT_KEY"),
                headers.get(AUTH_HEADER.lower()), method, path, request_body(event),
            )
            if actor != ("track-a", ""):
                raise RequestError(403, "Incident operation requires Track A")
        fields = request_fields(event) if method == "PATCH" else None
        if not internal and guarded and (method == "DELETE" or
                                         (fields is not None and fields.get("status") == "resolved")):
            raise RequestError(403, "Incident operation requires Track A")
        if internal and method == "PATCH" and fields.get("status") != "resolved":
            raise RequestError(400, "Expected incident resolution")
        if s3 is None:
            import boto3
            s3 = boto3.client("s3")
        bucket = os.environ["INCIDENT_BUCKET"]
        if method == "GET":
            if key is not None:
                stored = s3.get_object(Bucket=bucket, Key=key)
                with stored["Body"] as stream:
                    return response(200, json.load(stream))
            return response(200, {"items": read_incidents(s3, bucket)})
        if method == "POST":
            return create_incident(s3, bucket, request_fields(event))
        if method == "PATCH":
            return patch_incident(s3, bucket, key, fields)
        stored = s3.head_object(Bucket=bucket, Key=key)
        s3.delete_object(Bucket=bucket, Key=key, IfMatch=stored["ETag"])
        return response(204)
    except RequestError as error:
        return response(error.status, {"error": str(error)})
    except Exception as error:
        code = s3_error_code(error)
        if key and code in ("NoSuchKey", "NotFound", "404"):
            return response(404, {"error": "Incident not found"})
        if code in ("PreconditionFailed", "ConditionalRequestConflict", "412", "409"):
            return response(409, {"error": "Incident changed concurrently"})
        logging.exception("Failed to process %s %s", method, path)
        message = "Unable to load incidents" if method == "GET" else "Unable to save incident change"
        return response(500, {"error": message})
