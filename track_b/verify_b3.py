"""Check the complete B3 scenario against a fresh two-sample Compose project."""
import unittest

from track_b.verify_b1 import request

INCIDENT_URL = "http://127.0.0.1:8011"
REPORT_URL = "http://127.0.0.1:8012"
FINANCE_ID = "00000000-0000-4000-8000-000000000001"
IT_ID = "00000000-0000-4000-8000-000000000002"


class TriageReportingTest(unittest.TestCase):
    def call(self, method, url, path, body=None):
        status, payload = request(method, path, body, url=url)
        self.assertEqual(status, 200, f"{method} {url}{path}: {payload}")
        print(f"{method} {url}{path} -> HTTP {status}", flush=True)
        return payload

    def check_report(self, *, total, unassessed, high):
        report = self.call("GET", REPORT_URL, "/reports/triage")
        self.assertEqual(report, {
            "totalOpen": total,
            "bySeverity": {"unassessed": unassessed, "low": 0, "medium": 0, "high": high},
        })
        print(f"Triage report: {report}", flush=True)

    def test_reports_two_samples_across_the_incident_lifecycle(self):
        items = self.call("GET", INCIDENT_URL, "/incidents")["items"]
        self.assertEqual(
            sorted((row["id"], row["status"], row["severity"]) for row in items),
            [(FINANCE_ID, "new", "unassessed"), (IT_ID, "new", "unassessed")],
            "Start B3 against a fresh Compose project seeded with both samples",
        )
        self.check_report(total=2, unassessed=2, high=0)

        path = f"/incidents/{FINANCE_ID}"
        investigating = self.call("PATCH", INCIDENT_URL, path, {"status": "investigating", "severity": "high"})
        self.assertEqual((investigating["status"], investigating["severity"]), ("investigating", "high"))
        self.check_report(total=2, unassessed=1, high=1)

        resolved = self.call("PATCH", INCIDENT_URL, path, {"status": "resolved"})
        self.assertEqual((resolved["status"], resolved["severity"]), ("resolved", "high"))
        self.check_report(total=1, unassessed=1, high=0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
