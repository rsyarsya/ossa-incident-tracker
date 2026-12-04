"""Check the B1 HTTP contract and compare seeded rows with an independent SQL client."""
import json
import os
from pathlib import Path
import subprocess
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
URL = os.getenv("OSSA_B1_URL", "http://127.0.0.1:8011")


def request(method, path, body=None, *, url=URL):
    data = json.dumps(body).encode() if body is not None else None
    req = Request(url + path, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        result = urlopen(req, timeout=10)
    except HTTPError as error:
        result = error
    with result:
        content = result.read()
        return result.status, json.loads(content) if content else None


class IncidentContract(unittest.TestCase):
    def call(self, method, path, status, body=None):
        actual, value = request(method, path, body)
        self.assertEqual(actual, status, f"{method} {path}: {value}")
        print(f"{method} {path} -> {actual}", flush=True)
        return value

    def test_sample_records_and_sql_ids(self):
        samples = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((ROOT / "samples").glob("*.json"))]
        self.assertEqual(len(samples), 2)
        items = self.call("GET", "/incidents", 200)["items"]
        sample_ids = [s["id"] for s in samples]
        api_samples = sorted((s for s in items if s["id"] in sample_ids), key=lambda s: s["id"])
        self.assertEqual(api_samples, samples)
        sql = subprocess.run(
            ["docker", "compose", "-f", str(ROOT / "track_b/compose.yaml"), "exec", "-T", "db",
             "sh", "-ec", 'MYSQL_PWD="$MYSQL_PASSWORD" exec mysql -u "$MYSQL_USER" -D "$MYSQL_DATABASE" -N -B'],
            input="SELECT id FROM incidents ORDER BY id;", text=True, check=True, capture_output=True,
        ).stdout.splitlines()
        api_ids = sorted(s["id"] for s in items)
        self.assertEqual(api_ids, sql)
        print(f"HTTP IDs = {api_ids}\nSQL IDs  = {sql}", flush=True)

    def test_crud_transitions_and_validation(self):
        fields = dict(title=" B1 test ", description="Insiden uji B1", department="finance", category="phishing")
        self.call("POST", "/incidents", 400, {**fields, "department": "invalid"})
        self.call("POST", "/incidents", 400, {"title": "incomplete"})
        item = self.call("POST", "/incidents", 201, fields)
        path = "/incidents/" + str(UUID(item["id"]))
        self.addCleanup(request, "DELETE", path)
        self.assertEqual((item["title"], item["status"], item["severity"], item["assignee"]),
                         ("B1 test", "new", "unassessed", None))
        self.assertEqual(item["createdAt"], item["updatedAt"])
        self.assertIn(item, self.call("GET", "/incidents", 200)["items"])
        compact_path = "/incidents/" + UUID(item["id"]).hex
        self.call("PATCH", compact_path, 404, {"severity": "high"})
        self.call("DELETE", compact_path, 404)
        self.call("PATCH", path, 409, {"status": "resolved", "severity": "high"})
        self.assertIn(item, self.call("GET", "/incidents", 200)["items"])
        self.call("PATCH", path, 400, {"severity": "invalid"})
        triage = {"status": "investigating", "severity": "high", "assignee": "Analis"}
        changed = self.call("PATCH", path, 200, triage)
        for key, value in triage.items():
            self.assertEqual(changed[key], value)
        self.assertEqual(self.call("PATCH", path, 200, triage), changed)
        self.call("PATCH", path, 409, {"status": "new"})
        closed = self.call("PATCH", path, 200, {"status": "resolved"})
        self.assertEqual(closed["status"], "resolved")
        self.assertIn(closed, self.call("GET", "/incidents", 200)["items"])
        self.assertIsNone(self.call("DELETE", path, 204))
        self.assertNotIn(item["id"], [s["id"] for s in self.call("GET", "/incidents", 200)["items"]])
        self.call("PATCH", path, 404, triage)
        self.call("DELETE", path, 404)


if __name__ == "__main__":
    unittest.main(verbosity=2)
