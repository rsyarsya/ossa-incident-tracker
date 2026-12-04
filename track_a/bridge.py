import ipaddress
import json
import os
import re
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from track_a.service_auth import AUTH_HEADER


UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
TASKS = re.compile(rf"/incidents/{UUID}/tasks(?:/({UUID}))?(?:\?view=(active|archive))?")
INCIDENT = re.compile(rf"/incidents/{UUID}(/resolve)?")
UNAVAILABLE = {"error": "track_a_unavailable"}


def allowed(method, path):
    if path == "/health/ready":
        return method == "GET"
    if match := TASKS.fullmatch(path):
        if match[1] is not None:
            return match[2] is None and method in {"GET", "PATCH", "DELETE"}
        return method == "GET" or (method == "POST" and match[2] is None)
    if match := INCIDENT.fullmatch(path):
        return method == ("POST" if match[1] else "DELETE")
    return False


def handler(event, _context):
    method, path, body, token = (event.get(field) for field in ("method", "path", "body", "token"))
    if (
        not all(isinstance(value, str) for value in (method, path, body, token))
        or len(body) > 16384
        or len(token) > 4096
        or not allowed(method, path)
    ):
        return {"status": 400, "body": {"error": "invalid_bridge_request"}}
    try:
        address = ipaddress.IPv4Address(os.environ["OSSA_TRACK_A_ADDRESS"])
        if not address.is_private:
            raise ValueError("Track A EC2 must use a private address")
        request = Request(
            f"http://{address}:8000{path}", data=body.encode() if body else None,
            headers={"Content-Type": "application/json", AUTH_HEADER: token}, method=method,
        )
        with urlopen(request, timeout=12) as result:
            return {"status": result.status, "body": json.load(result) if result.status != 204 else None}
    except HTTPError as error:
        if error.code in {400, 403, 404, 409}:
            try:
                return {"status": error.code, "body": json.load(error)}
            except ValueError:
                return {"status": error.code, "body": {"error": "invalid_track_a_request"}}
        return {"status": 503, "body": UNAVAILABLE}
    except (URLError, TimeoutError, ValueError, KeyError):
        return {"status": 503, "body": UNAVAILABLE}
