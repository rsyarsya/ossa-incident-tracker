import hashlib
import hmac
import json
import logging
import os
import secrets
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import UUID

from track_a.service_auth import sign_request

if __package__:
    from .attachments import AttachmentError, AttachmentStorage
else:
    from attachments import AttachmentError, AttachmentStorage


HTML = Path(__file__).with_name("index.html").read_text(encoding="utf-8")
SAMPLES = {
    "00000000-0000-4000-8000-000000000001",
    "00000000-0000-4000-8000-000000000002",
}
MARKER = "[OSSA web demo] "
REPORT_MARKER = "[OSSA web report] "
COOKIE = "__Host-ossa-v2"
SESSION_SECONDS = 3600
PORTALS = {"/lapor": "reporter", "/tim-it": "it"}


def reply(status, body, content_type="application/json", cookies=()):
    image_origin = ""
    if bucket := os.environ.get("OSSA_ATTACHMENT_BUCKET"):
        image_origin = f" https://{bucket}.s3.us-east-1.amazonaws.com"
    return {
        "statusCode": status,
        "headers": {
            "Content-Type": content_type,
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": (
                "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                f"connect-src 'self'{image_origin}; img-src 'self' blob:{image_origin}; "
                "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
            ),
        },
        "body": body if content_type.startswith("text/") else json.dumps(body),
        "cookies": list(cookies),
    }


def sign(value):
    key = os.environ["OSSA_SESSION_KEY"].encode()
    return hmac.new(key, value.encode(), hashlib.sha256).hexdigest()


def accounts():
    return json.loads(os.environ.get("OSSA_ACCOUNTS", "{}"))


def session_user(event):
    for cookie in event.get("cookies", []):
        name, _, token = cookie.partition("=")
        if name != COOKIE:
            continue
        payload, sep, signature = token.rpartition(".")
        username, dot, expires = payload.rpartition(".")
        if not sep or not dot or not expires.isdecimal() or len(expires) > 12:
            return None
        account = accounts().get(username)
        if account and int(expires) > time.time() and hmac.compare_digest(
            signature.encode(), sign(f"session.{payload}.{account['password_hash']}").encode(),
        ):
            return username, account
    return None


def session_cookie(token, age):
    return f"{COOKIE}={token}; Max-Age={age}; Path=/; Secure; HttpOnly; SameSite=Strict"


def upstream(method, path, fields=None):
    import boto3
    from botocore.auth import SigV4Auth
    from botocore.awsrequest import AWSRequest

    session = boto3.Session()
    url = os.environ["OSSA_API_URL"].rstrip("/") + path
    data = json.dumps(fields).encode() if fields is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    request = AWSRequest(method=method, url=url, data=data, headers=headers)
    SigV4Auth(session.get_credentials().get_frozen_credentials(), "lambda", "us-east-1").add_auth(request)
    try:
        with urlopen(Request(url, data=data, headers=dict(request.headers), method=method), timeout=8) as result:
            return result.status, json.loads(result.read()) if result.status != 204 else None
    except HTTPError as error:
        if error.code in (400, 404, 409):
            return error.code, json.loads(error.read())
        return 502, {"error": f"Track C merespons HTTP {error.code}."}
    except (URLError, TimeoutError):
        return 502, {"error": "Track C belum bisa dihubungi."}


def demo_record(item):
    value = item.get("description", "")
    if not isinstance(value, str):
        return None
    if value.startswith(REPORT_MARKER):
        username, _, rest = value[len(REPORT_MARKER):].partition(".")
        nonce, _, rest = rest.partition(".")
        signature, separator, description = rest.partition(".")
        if separator and hmac.compare_digest(
            signature.encode(), sign(f"reporter.{username}.{nonce}.{description}").encode(),
        ):
            return description, username
        return None
    if not value.startswith(MARKER):
        return None
    nonce, _, rest = value[len(MARKER):].partition(".")
    signature, separator, description = rest.partition(".")
    if separator and hmac.compare_digest(
        signature.encode(), sign(f"report.{nonce}.{description}").encode(),
    ):
        return description, None
    return None


def show(item):
    demo = demo_record(item)
    return {
        **item,
        "description": item["description"] if demo is None else demo[0],
        "reportedBy": None if demo is None else demo[1],
        "editable": demo is not None and item["id"] not in SAMPLES,
    }


def read_json(event):
    body = event.get("body") or ""
    if len(body) > 8192 or event.get("isBase64Encoded"):
        raise ValueError
    fields = json.loads(body)
    if not isinstance(fields, dict):
        raise ValueError
    return fields


def call_track_a(method, path, fields, username, account):
    import boto3
    from botocore.config import Config
    from botocore.exceptions import BotoCoreError, ClientError

    body = json.dumps(fields, separators=(",", ":")) if fields is not None else ""
    unavailable = (503, {"error": "track_a_unavailable"})
    try:
        token = sign_request(
            os.environ["OSSA_TRACK_A_GATEWAY_KEY"], method, path, body.encode(),
            username, account.get("display_name") or username,
        )
        client = boto3.client(
            "lambda", region_name="us-east-1",
            config=Config(connect_timeout=2, read_timeout=16, retries={"total_max_attempts": 1}),
        )
        response = client.invoke(
            FunctionName=os.environ["OSSA_TRACK_A_BRIDGE"],
            Payload=json.dumps({"method": method, "path": path, "body": body, "token": token}).encode(),
        )
        if response.get("FunctionError"):
            return unavailable
        result = json.load(response["Payload"])
        return result["status"], result["body"]
    except (BotoCoreError, ClientError, OSError, ValueError, KeyError):
        return unavailable


def task_request(event, method, path, username, account):
    prefix, _, tail = path.removeprefix("/api/incidents/").partition("/tasks")
    try:
        identifier = str(UUID(prefix))
        task = "/" + str(UUID(tail[1:])) if tail.startswith("/") else ""
    except ValueError:
        return reply(404, {"error": "Tugas atau insiden tidak ditemukan."})
    if tail != task or method not in ({"GET", "PATCH", "DELETE"} if task else {"GET", "POST"}):
        return reply(404, {"error": "Halaman tidak ditemukan."})
    status, incident = upstream("GET", "/incidents/" + identifier)
    if status != 200:
        return reply(status, incident)
    if identifier in SAMPLES:
        if method != "GET":
            return reply(404, {"error": "Insiden demo tidak ditemukan."})
    elif demo_record(incident) is None:
        return reply(404, {"error": "Insiden demo tidak ditemukan."})
    view = (event.get("queryStringParameters") or {}).get("view")
    query = ""
    if view is not None:
        if view not in {"active", "archive"} or method != "GET" or task:
            return reply(400, {"error": "invalid_task_view"})
        query = "?view=" + view
    try:
        fields = read_json(event) if method in {"POST", "PATCH"} else None
    except ValueError:
        return reply(400, {"error": "invalid_task_fields"})
    if fields is not None and "assignee" in fields:
        candidate = fields["assignee"]
        if not isinstance(candidate, str) or accounts().get(candidate, {}).get("role") != "it":
            return reply(400, {"error": "invalid_task_assignee"})
    status, result = call_track_a(
        method, f"/incidents/{identifier}/tasks{task}{query}", fields, username, account,
    )
    return {**reply(204, None), "body": ""} if status == 204 else reply(status, result)


def login(event, role):
    try:
        fields = read_json(event)
        username = fields["username"].strip().lower()
        candidate = hashlib.sha256(fields["password"].encode()).hexdigest()
    except (ValueError, KeyError, AttributeError):
        return reply(400, {"error": "Masukkan nama pengguna dan kata sandi."})
    account = accounts().get(username, {})
    match = secrets.compare_digest(candidate, account.get("password_hash", "0" * 64))
    if not match or account.get("role") != role:
        return reply(401, {"error": "Akun atau kata sandi tidak cocok untuk halaman ini."})
    expires = int(time.time()) + SESSION_SECONDS
    payload = f"{username}.{expires}"
    token = payload + "." + sign(f"session.{payload}.{account['password_hash']}")
    return reply(200, {}, cookies=[session_cookie(token, SESSION_SECONDS)])


def attachment_storage():
    import boto3
    from botocore.config import Config

    return AttachmentStorage(
        boto3.client("s3", region_name="us-east-1", endpoint_url="https://s3.us-east-1.amazonaws.com",
                     config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"})),
        os.environ["OSSA_ATTACHMENT_BUCKET"], sign,
    )


def cleanup_attachment(incident):
    if os.environ.get("OSSA_ATTACHMENT_BUCKET"):
        try:
            attachment_storage().delete(incident)
        except Exception:
            logging.exception("OSSAAttachment ready_cleanup_failed incident_id=%s", incident)
            return reply(502, {"error": "Pembersihan lampiran belum selesai. Coba hapus lagi."})
    return None


def attachment_route(path, method, role, username, event):
    identifier, _, action = path.removeprefix("/api/incidents/").partition("/attachment/")
    routes = {"upload": ("POST", "reporter"), "complete": ("POST", "reporter"), "preview": ("GET", "it")}
    if action not in routes or routes[action][0] != method:
        return reply(404, {"error": "Halaman tidak ditemukan."})
    if routes[action][1] != role:
        return reply(403, {"error": "Akun ini tidak memiliki izin untuk tindakan tersebut."})
    if not os.environ.get("OSSA_ATTACHMENT_BUCKET"):
        return reply(404, {"error": "Lampiran belum tersedia."})
    try:
        incident = str(UUID(identifier))
    except ValueError:
        return reply(404, {"error": "Insiden tidak ditemukan."})

    status, data = upstream("GET", "/incidents")
    if status != 200:
        return reply(status, data)
    report = next((item for item in data["items"] if item["id"] == incident), None)
    record = demo_record(report) if report else None
    if record is None or (role == "reporter" and record[1] != username):
        return reply(404, {"error": "Insiden tidak ditemukan."})

    try:
        storage = attachment_storage()
        if action == "preview":
            result = storage.preview(incident)
        else:
            try:
                fields = read_json(event)
            except ValueError:
                return reply(400, {"error": "Data lampiran harus berupa JSON."})
            if action == "upload":
                result = storage.issue(incident, username, fields)
            else:
                storage.complete(incident, username, fields.get("ticket"))
                status, latest = upstream("GET", "/incidents")
                if status != 200:
                    return reply(status, latest)
                if not any(item["id"] == incident for item in latest["items"]):
                    storage.delete(incident)
                    return reply(404, {"error": "Insiden sudah dihapus."})
                result = {"ready": True}
    except AttachmentError as error:
        return reply(error.status, {"error": str(error)})
    except Exception:
        logging.exception("OSSAAttachment failed action=%s incident_id=%s", action, incident)
        return reply(502, {"error": "Lampiran belum bisa diproses. Coba lagi."})
    logging.info("OSSAAttachment action=%s incident_id=%s user=%s", action, incident, username)
    return reply(200, result)


def handler(event, _context):
    path = event.get("rawPath", "")
    context = event["requestContext"]
    method = context["http"]["method"]
    if method == "GET" and path in {"/", *PORTALS}:
        return reply(200, HTML, "text/html; charset=utf-8")
    if method in {"POST", "PATCH", "DELETE"}:
        origin = event.get("headers", {}).get("origin")
        allowed_origins = {"https://" + context["domainName"]}
        if web_origin := os.environ.get("OSSA_WEB_ORIGIN"):
            allowed_origins.add(web_origin)
        if origin not in allowed_origins:
            return reply(403, {"error": "Origin tidak diizinkan."})
    if method == "POST" and path.endswith("/login") and path[:-6] in PORTALS:
        return login(event, PORTALS[path[:-6]])
    if method == "POST" and path == "/logout":
        return reply(200, {}, cookies=[session_cookie("", 0)])
    user = session_user(event)
    if user is None:
        return reply(401, {"error": "Masuk untuk membuka OSSA."})
    username, account = user
    role = account["role"]
    track_a = bool(os.environ.get("OSSA_TRACK_A_BRIDGE"))
    if path == "/session" and method == "GET":
        session = {"username": username, "role": role, "department": account.get("department")}
        if os.environ.get("OSSA_ATTACHMENT_BUCKET"):
            session["attachments"] = True
        if track_a and role == "it":
            session["taskOwners"] = [
                [name, other.get("display_name") or name]
                for name, other in sorted(accounts().items()) if other.get("role") == "it"
            ]
        return reply(200, session)
    if path.startswith("/api/incidents/") and "/attachment/" in path:
        return attachment_route(path, method, role, username, event)
    required_role = "reporter" if path == "/api/incidents" and method == "POST" else "it"
    if role != required_role:
        return reply(403, {"error": "Akun ini tidak memiliki izin untuk tindakan tersebut."})

    if track_a and path.startswith("/api/incidents/") and "/tasks" in path:
        return task_request(event, method, path, username, account)

    if path == "/api/incidents":
        if method == "GET":
            status, data = upstream("GET", "/incidents")
            if status != 200:
                return reply(status, data)
            return reply(200, {"items": [
                show(item) for item in data["items"]
                if item["id"] in SAMPLES or demo_record(item) is not None
            ]})
        if method == "POST":
            try:
                fields = read_json(event)
                description = fields.get("description")
                if not isinstance(description, str) or not description.strip():
                    raise ValueError
                description = description.strip()
                nonce = secrets.token_hex(16)
                signature = sign(f"reporter.{username}.{nonce}.{description}")
                fields["description"] = f"{REPORT_MARKER}{username}.{nonce}.{signature}.{description}"
                fields["department"] = account["department"]
            except ValueError:
                return reply(400, {"error": "Isi deskripsi insiden."})
            status, data = upstream("POST", "/incidents", fields)
            return reply(status, {"id": data["id"]} if status == 201 else data)

    if path.startswith("/api/incidents/") and method in {"PATCH", "DELETE"}:
        try:
            incident_id = str(UUID(path.removeprefix("/api/incidents/")))
        except ValueError:
            return reply(404, {"error": "Insiden tidak ditemukan."})
        incident_path = "/incidents/" + incident_id
        if track_a:
            status, data = upstream("GET", incident_path)
            if status not in {200, 404}:
                return reply(status, data)
            report = data if status == 200 else None
        else:
            status, data = upstream("GET", "/incidents")
            if status != 200:
                return reply(status, data)
            report = next((item for item in data["items"] if item["id"] == incident_id), None)
        if incident_id in SAMPLES or (report is not None and demo_record(report) is None):
            return reply(404, {"error": "Insiden demo tidak ditemukan."})
        if report is None and not (track_a and method == "DELETE"):
            if method == "DELETE":
                failed = cleanup_attachment(incident_id)
                if failed:
                    return failed
            return reply(404, {"error": "Insiden demo tidak ditemukan."})
        try:
            fields = read_json(event) if method == "PATCH" else None
        except ValueError:
            return reply(400, {"error": "Isi perubahan dalam format JSON."})
        if track_a and method == "DELETE":
            status, data = call_track_a(method, incident_path, None, username, account)
        elif track_a and fields is not None and fields.get("status") == "resolved":
            status, data = call_track_a("POST", incident_path + "/resolve", fields, username, account)
            if status == 200 and report["status"] == "resolved":
                changes = {
                    name: value for name, value in fields.items()
                    if name != "status" and data.get(name) != value
                }
                if changes:
                    status, data = upstream("PATCH", incident_path, changes)
        else:
            status, data = upstream(method, incident_path, fields)
        if status == 204 or (status == 404 and method == "DELETE" and report is None):
            failed = cleanup_attachment(incident_id)
            if failed:
                return failed
            if status == 204:
                return {**reply(status, None), "body": ""}
        return reply(status, show(data) if status == 200 else data)
    return reply(404, {"error": "Halaman tidak ditemukan."})
