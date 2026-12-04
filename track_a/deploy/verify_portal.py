"""Verify the Track A lifecycle and outage behavior through an OSSA demo portal."""
import argparse
import json
from datetime import datetime, timezone
from getpass import getpass
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import uuid4


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Portal:
    def __init__(self, url):
        self.url = url
        self.log = []
        self.opener = build_opener(NoRedirects())

    def call(self, method, path, expected, payload=None, cookie=None, wrong_origin=False):
        headers = {"Origin": "https://foreign.example" if wrong_origin else self.url}
        if cookie:
            headers["Cookie"] = cookie
        data = None
        if payload is not None:
            data = json.dumps(payload).encode()
            headers["Content-Type"] = "application/json"
        request = Request(self.url + path, data=data, headers=headers, method=method)
        try:
            response = self.opener.open(request, timeout=32)
        except HTTPError as error:
            response = error
        with response:
            observed = f"{method} {path} expected={expected} observed={response.status}"
            self.log.append(observed)
            print(observed, flush=True)
            require(response.status == expected, observed)
            raw = response.read()
            body = json.loads(raw) if raw else None
            return body, response.headers.get("Set-Cookie", "").split(";", 1)[0]

    def login(self, name, role):
        secret = getpass(f"Kata sandi akun demo {name}: ")
        path = "/lapor/login" if role == "reporter" else "/tim-it/login"
        _, cookie = self.call("POST", path, 200, {"username": name, "password": secret})
        require(cookie.startswith("__Host-ossa-v2="), "Cookie login OSSA tidak diterima.")
        user, _ = self.call("GET", "/session", 200, cookie=cookie)
        require(user.get("username") == name and user.get("role") == role, "Identitas sesi tidak cocok.")
        return cookie

    def report(self, title, cookie):
        document, _ = self.call("POST", "/api/incidents", 201, {
            "title": title, "description": "Laporan fiktif untuk uji Track A.", "category": "other",
        }, cookie)
        return "/api/incidents/" + document["id"]

    def task(self, path, title, assignee, cookie):
        body, _ = self.call("POST", path + "/tasks", 201, {
            "title": title, "assignee": assignee, "requestId": str(uuid4()),
        }, cookie)
        return body

    def snapshot(self, path, archived_id, cookie):
        active, _ = self.call("GET", path + "/tasks?view=active", 200, cookie=cookie)
        archive, _ = self.call("GET", path + "/tasks?view=archive", 200, cookie=cookie)
        detail, _ = self.call("GET", path + "/tasks/" + archived_id, 200, cookie=cookie)
        return {"active": active["items"], "archive": archive["items"], "detail": detail}

    def check_incident(self, path, status, cookie):
        data, _ = self.call("GET", "/api/incidents", 200, cookie=cookie)
        state = next((item["status"] for item in data["items"] if path.endswith("/" + item["id"])), None)
        require(state == status, f"Status insiden diharapkan {status}, ditemukan {state}.")


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def write_json(path, body):
    path.write_text(json.dumps(body, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def setup(portal, args, first):
    second = portal.login(args.second_it, "it")
    reporter = portal.login(args.reporter, "reporter")
    path = portal.report("OSSA Track A — verifikasi " + str(uuid4())[:8], reporter)
    base = path + "/tasks"
    portal.call("PATCH", path, 200, {"status": "investigating"}, first)
    active = portal.task(path, "Periksa access point", args.first_it, first)
    duplicate = portal.task(path, "Tugas duplikat", args.first_it, first)
    detail = base + "/" + duplicate["id"]
    for api in (base, base + "?view=archive", detail):
        portal.call("GET", api, 401)
        portal.call("GET", api, 403, cookie=reporter)
    portal.call("PATCH", detail, 401, {"version": 1, "status": "in_progress"})
    portal.call("PATCH", detail, 403, {"version": 1, "status": "in_progress"}, reporter)
    portal.call("PATCH", detail, 403, {"version": 1, "status": "in_progress"}, first, wrong_origin=True)
    portal.call("PATCH", detail, 400, {"version": 1, "status": "in_progress", "actorId": "palsu"}, second)
    portal.call("DELETE", detail, 409, cookie=second)
    conflict, _ = portal.call("PATCH", path, 409, {"status": "resolved"}, first)
    require(conflict.get("code") == "open_tasks", "Penutupan tidak melaporkan tugas terbuka.")
    require({item["id"] for item in conflict["openTasks"]} == {active["id"], duplicate["id"]},
            "Daftar tugas penghalang penutupan tidak cocok.")
    started, _ = portal.call("PATCH", detail, 200, {"version": 1, "status": "in_progress"}, second)
    require(started["assignee"] == args.first_it, "Perubahan status mengganti penanggung jawab.")
    portal.call("PATCH", detail, 200, {"version": 2, "status": "cancelled", "reason": "Duplikat"}, first)
    portal.call("DELETE", detail, 204, cookie=first)
    before = portal.snapshot(path, duplicate["id"], second)
    require([item["id"] for item in before["active"]] == [active["id"]], "Daftar aktif tidak cocok.")
    require([item["id"] for item in before["archive"]] == [duplicate["id"]], "Daftar Arsip tidak cocok.")
    require(before["detail"]["status"] == "cancelled", "Arsip mengubah status tugas.")
    events = before["detail"]["history"]
    require([(event["actorId"], event["fromStatus"], event["toStatus"]) for event in events] == [
        (args.second_it, "open", "in_progress"),
        (args.first_it, "in_progress", "cancelled"),
    ], "Urutan riwayat atau identitas pelaku tidak cocok.")
    require(events[-1]["reason"] == "Duplikat", "Alasan pembatalan hilang.")
    portal.check_incident(path, "investigating", first)
    write_json(args.output / "A4-persistence-before-after.json", {
        "portal": portal.url, "path": path, "activeId": active["id"], "archivedId": duplicate["id"],
        "before": before, "checks": [],
    })


def followup(portal, args, first):
    snapshot_file = args.output / "A4-persistence-before-after.json"
    state = json.loads(snapshot_file.read_text(encoding="utf-8"))
    require(state["portal"] == portal.url, "Bukti berasal dari portal lain.")
    path = state["path"]
    if args.phase == "offline":
        portal.call("GET", path + "/tasks", 503, cookie=first)
        portal.call("PATCH", path, 503, {"status": "resolved"}, first)
        portal.check_incident(path, "investigating", first)
        reporter = portal.login(args.reporter, "reporter")
        portal.report("OSSA Track A — pelaporan saat gangguan", reporter)
    else:
        after = portal.snapshot(path, state["archivedId"], first)
        require(after == state["before"], "Data sebelum dan setelah pemulihan berbeda.")
        state["checks"].append({"at": datetime.now(timezone.utc).isoformat(), "after": after})
        write_json(snapshot_file, state)
        if args.finish:
            old = state["before"]["active"][0]
            portal.call("PATCH", path + "/tasks/" + state["activeId"], 200, {
                "status": "done", "version": old["version"],
            }, first)
            portal.check_incident(path, "investigating", first)
            incident, _ = portal.call("PATCH", path, 200, {"status": "resolved"}, first)
            require(incident["status"] == "resolved", "Penutupan manual belum diterapkan.")
            portal.call("DELETE", path, 409, cookie=first)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("setup", "offline", "recovered"))
    parser.add_argument("portal")
    parser.add_argument("output", type=Path)
    parser.add_argument("--first-it", required=True)
    parser.add_argument("--second-it")
    parser.add_argument("--reporter")
    parser.add_argument("--finish", action="store_true")
    args = parser.parse_args(argv)
    url = urlsplit(args.portal)
    local = url.scheme == "http" and url.hostname == "127.0.0.1"
    if (
        (url.scheme != "https" and not local) or not url.hostname or url.username is not None
        or url.path not in ("", "/") or url.query or url.fragment
    ):
        parser.error("Use the demo HTTPS origin or an isolated HTTP loopback fixture.")
    if args.phase == "setup" and (not args.second_it or args.second_it == args.first_it):
        parser.error("Setup requires two different IT accounts.")
    if args.phase in {"setup", "offline"} and not args.reporter:
        parser.error("This phase requires a reporter account.")
    if args.finish and args.phase != "recovered":
        parser.error("--finish is only valid after recovery.")
    args.output.mkdir(parents=True, exist_ok=True)
    if args.phase == "setup" and (args.output / "A4-persistence-before-after.json").exists():
        parser.error("Use a new evidence directory for a new run.")

    portal = Portal(args.portal.rstrip("/"))
    filename = "A4-access-matrix.txt" if args.phase == "setup" else "A4-outage-recovery.txt"
    started = datetime.now(timezone.utc).isoformat()
    passed = False
    try:
        first = portal.login(args.first_it, "it")
        if args.phase == "setup":
            setup(portal, args, first)
        else:
            followup(portal, args, first)
        passed = True
    finally:
        finished = datetime.now(timezone.utc).isoformat()
        with (args.output / filename).open("a", encoding="utf-8") as log:
            log.write(f"{args.phase} {started} to {finished} passed={passed}\n")
            log.write("\n".join(portal.log) + "\n")


if __name__ == "__main__":
    main()
