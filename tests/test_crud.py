import io
import json
import os
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from handler import lambda_handler


REPORT = {
    "title": "Test report",
    "description": "Fictitious payment request",
    "department": "finance",
    "category": "phishing",
}


@patch.dict(os.environ, {"INCIDENT_BUCKET": "test-bucket"})
class IncidentMutationTest(unittest.TestCase):
    def setUp(self):
        self.s3 = Mock()
        fixtures = Path(__file__).resolve().parents[1] / "samples"
        self.sample = fixtures / "00000000-0000-4000-8000-000000000001.json"
        self.key = "incidents/" + self.sample.name
        self.s3.get_object.return_value = {
            "Body": io.BytesIO(self.sample.read_bytes()),
            "ETag": '"sample-version"',
        }

    def request(self, method, path, body=None):
        event = {"rawPath": path, "requestContext": {"http": {"method": method}}}
        if body is not None:
            event["body"] = json.dumps(body)
        return lambda_handler(event, None, s3=self.s3)

    def test_create_persists_new_incident_and_returns_its_id(self):
        response = self.request("POST", "/incidents", REPORT)
        self.assertEqual(response["statusCode"], 201)
        incident = json.loads(response["body"])
        put = self.s3.put_object.call_args.kwargs
        self.assertEqual(put["Key"], f'incidents/{incident["id"]}.json')
        self.assertEqual(put["IfNoneMatch"], "*")
        self.assertEqual(json.loads(put["Body"]), incident)
        self.assertEqual(incident["status"], "new")
        self.assertEqual(incident["severity"], "unassessed")
        self.assertIsNone(incident["assignee"])

    def test_unknown_department_is_rejected_before_writing(self):
        response = self.request("POST", "/incidents", {**REPORT, "department": "unknown"})
        self.assertEqual(response["statusCode"], 400)
        self.s3.put_object.assert_not_called()

    def test_patch_persists_triage_and_preserves_report(self):
        path = "/incidents/" + self.sample.stem
        response = self.request("PATCH", path, {"status": "investigating", "severity": "high"})
        self.assertEqual(response["statusCode"], 200)
        incident = json.loads(response["body"])
        put = self.s3.put_object.call_args.kwargs
        self.assertEqual(put["Key"], self.key)
        self.assertEqual(put["IfMatch"], '"sample-version"')
        self.assertEqual(json.loads(put["Body"]), incident)
        self.assertEqual(incident["status"], "investigating")
        self.assertEqual(incident["severity"], "high")
        original = json.loads(self.sample.read_bytes())
        for field in ("id", "title", "description", "department", "category", "createdAt"):
            self.assertEqual(incident[field], original[field])
        self.assertNotEqual(incident["updatedAt"], original["updatedAt"])

    def test_new_incident_cannot_skip_to_resolved(self):
        response = self.request("PATCH", "/incidents/" + self.sample.stem, {"status": "resolved"})
        self.assertEqual(response["statusCode"], 409)
        self.s3.put_object.assert_not_called()

    def test_delete_removes_only_requested_version(self):
        self.s3.head_object.return_value = {"ETag": '"sample-version"'}
        response = self.request("DELETE", "/incidents/" + self.sample.stem)
        self.assertEqual(response["statusCode"], 204)
        self.assertFalse(response.get("body"))
        self.s3.delete_object.assert_called_once_with(
            Bucket="test-bucket", Key=self.key, IfMatch='"sample-version"'
        )
