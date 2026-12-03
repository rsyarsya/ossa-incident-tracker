import json
import unittest
from unittest.mock import patch

from demo_web.gateway import REPORT_MARKER, sign
from test_web_demo import ACCOUNTS, request

INCIDENT = "014c0d2f-05fe-4ad1-b351-c1d3b10fe3e7"
PATH = "/api/incidents/" + INCIDENT + "/attachment/"


@patch.dict("os.environ", {
    "OSSA_ACCOUNTS": ACCOUNTS,
    "OSSA_SESSION_KEY": "test-key",
    "OSSA_ATTACHMENT_BUCKET": "ossa-test-attachments",
})
class AttachmentAccessTest(unittest.TestCase):
    def login(self, portal, username, password):
        result = request("POST", portal + "/login", {"username": username, "password": password})
        return result["cookies"][0].split(";", 1)[0]

    def incident(self, owner):
        signature = sign(f"reporter.{owner}.nonce.Contoh")
        return (200, {"items": [{"id": INCIDENT, "description": f"{REPORT_MARKER}{owner}.nonce.{signature}.Contoh"}]})

    @patch("demo_web.gateway.upstream")
    def test_reporter_cannot_upload_to_another_report(self, upstream):
        upstream.return_value = self.incident("hr-demo")
        cookie = self.login("/lapor", "finance-demo", "finance-code")
        reply = request("POST", PATH + "upload", {"type": "image/png", "size": 1024}, cookie)
        self.assertEqual(reply["statusCode"], 404)

    @patch("demo_web.gateway.upstream")
    def test_owner_gets_upload_ticket_but_cannot_preview(self, upstream):
        upstream.return_value = self.incident("finance-demo")
        cookie = self.login("/lapor", "finance-demo", "finance-code")
        with patch("demo_web.gateway.attachment_storage") as storage:
            storage.return_value.issue.return_value = {"ticket": "example"}
            reply = request("POST", PATH + "upload", {"type": "image/png", "size": 1024}, cookie)
            self.assertEqual(reply["statusCode"], 200)
            storage.return_value.issue.assert_called_once_with(INCIDENT, "finance-demo", {"type": "image/png", "size": 1024})
        self.assertEqual(request("GET", PATH + "preview", cookie=cookie)["statusCode"], 403)

    @patch("demo_web.gateway.upstream")
    def test_it_gets_private_preview_but_cannot_upload(self, upstream):
        upstream.return_value = self.incident("finance-demo")
        cookie = self.login("/tim-it", "it-demo", "it-code")
        with patch("demo_web.gateway.attachment_storage") as storage:
            storage.return_value.preview.return_value = {"url": "https://s3.example/presigned"}
            reply = request("GET", PATH + "preview", cookie=cookie)
            self.assertEqual(reply["statusCode"], 200)
            self.assertEqual(json.loads(reply["body"]), {"url": "https://s3.example/presigned"})
        self.assertEqual(request("POST", PATH + "upload", {}, cookie)["statusCode"], 403)


    @patch("demo_web.gateway.upstream")
    def test_finalize_cleans_preview_if_report_disappears(self, upstream):
        upstream.side_effect = [self.incident("finance-demo"), (200, {"items": []})]
        cookie = self.login("/lapor", "finance-demo", "finance-code")
        with patch("demo_web.gateway.attachment_storage") as storage:
            reply = request("POST", PATH + "complete", {"ticket": "test"}, cookie)
            self.assertEqual(reply["statusCode"], 404)
            storage.return_value.delete.assert_called_once_with(INCIDENT)

    @patch("demo_web.gateway.upstream")
    def test_delete_exposes_cleanup_error_and_allows_retry(self, upstream):
        upstream.side_effect = [self.incident("finance-demo"), (204, None), (200, {"items": []})]
        cookie = self.login("/tim-it", "it-demo", "it-code")
        with patch("demo_web.gateway.attachment_storage") as storage:
            storage.return_value.delete.side_effect = [OSError("S3 unavailable"), None]
            path = "/api/incidents/" + INCIDENT
            with self.assertLogs(level="ERROR"):
                self.assertEqual(request("DELETE", path, cookie=cookie)["statusCode"], 502)
            self.assertEqual(request("DELETE", path, cookie=cookie)["statusCode"], 404)
            self.assertEqual(storage.return_value.delete.call_count, 2)
