import json
import hashlib
import unittest
from unittest.mock import patch

from demo_web.gateway import handler


ACCOUNTS = json.dumps({
    "finance-demo": {
        "role": "reporter", "department": "finance",
        "password_hash": hashlib.sha256(b"finance-code").hexdigest(),
    },
    "it-demo": {"role": "it", "password_hash": hashlib.sha256(b"it-code").hexdigest()},
})


def request(method, path, body=None, cookie=None, origin="https://demo.example"):
    return handler({
        "rawPath": path,
        "requestContext": {"domainName": "demo.example", "http": {"method": method}},
        "headers": {"origin": origin},
        "body": json.dumps(body),
        "cookies": [] if not cookie else [cookie],
    }, None)


class DemoAccessTest(unittest.TestCase):
    @patch.dict("os.environ", {
        "OSSA_ACCOUNTS": ACCOUNTS,
        "OSSA_SESSION_KEY": "test-key",
        "OSSA_WEB_ORIGIN": "https://demo.cloudfront.net",
    })
    def test_login_accepts_the_configured_cloudfront_origin(self):
        credentials = {"username": "finance-demo", "password": "finance-code"}
        for origin, status in (
            ("https://demo.example", 200),
            ("https://demo.cloudfront.net", 200),
            ("https://unrelated.cloudfront.net", 403),
            (None, 403),
        ):
            with self.subTest(origin=origin):
                result = request("POST", "/lapor/login", credentials, origin=origin)
                self.assertEqual(result["statusCode"], status)

    @patch("demo_web.gateway.upstream")
    def test_anonymous_request_cannot_read_or_write(self, upstream):
        for method in ("GET", "POST"):
            event = {
                "rawPath": "/api/incidents",
                "requestContext": {
                    "domainName": "demo.example",
                    "http": {"method": method},
                },
                "headers": {"origin": "https://demo.example"},
                "body": json.dumps({"title": "Probe"}),
            }
            self.assertEqual(handler(event, None)["statusCode"], 401)
        upstream.assert_not_called()

    @patch.dict("os.environ", {
        "OSSA_ACCOUNTS": ACCOUNTS,
        "OSSA_SESSION_KEY": "test-session-key",
    })
    @patch("demo_web.gateway.upstream")
    def test_session_can_read_examples_but_cannot_delete_them(self, upstream):
        example = "00000000-0000-4000-8000-000000000001"
        upstream.return_value = (200, {"items": [
            {"id": example, "description": "Contoh"},
            {"id": "other", "description": "Outside this demo"},
            {"id": "spoofed", "description": "[OSSA web demo] Looks like a demo report"},
        ]})
        event = {
            "rawPath": "/tim-it/login",
            "requestContext": {"domainName": "demo.example", "http": {"method": "POST"}},
            "headers": {"origin": "https://demo.example"},
            "body": json.dumps({"username": "it-demo", "password": "it-code"}),
        }
        login = handler(event, None)
        self.assertEqual(login["statusCode"], 200)
        event["cookies"] = [login["cookies"][0].split(";", 1)[0]]
        event["rawPath"] = "/api/incidents"
        event["requestContext"]["http"]["method"] = "GET"
        items = json.loads(handler(event, None)["body"])["items"]
        self.assertEqual([(item["id"], item["editable"]) for item in items], [(example, False)])

        event["rawPath"] += "/" + example
        event["requestContext"]["http"]["method"] = "DELETE"
        self.assertEqual(handler(event, None)["statusCode"], 404)
        self.assertTrue(all(call.args[0] == "GET" for call in upstream.call_args_list))

    @patch.dict("os.environ", {"OSSA_ACCOUNTS": ACCOUNTS, "OSSA_SESSION_KEY": "test-key"})
    @patch("demo_web.gateway.upstream")
    def test_reporter_is_bound_to_department_and_cannot_triage(self, upstream):
        credentials = {"username": "finance-demo", "password": "finance-code"}
        self.assertEqual(request("POST", "/tim-it/login", credentials)["statusCode"], 401)
        login = request("POST", "/lapor/login", credentials)
        self.assertEqual(login["statusCode"], 200)
        cookie = login["cookies"][0].split(";", 1)[0]
        incident = "014c0d2f-05fe-4ad1-b351-c1d3b10fe3e7"
        self.assertEqual(request("GET", "/api/incidents", cookie=cookie)["statusCode"], 403)
        for method in ("PATCH", "DELETE"):
            self.assertEqual(request(method, "/api/incidents/" + incident, cookie=cookie)["statusCode"], 403)
        upstream.assert_not_called()
        upstream.return_value = (201, {"id": incident})
        result = request("POST", "/api/incidents", {
            "title": "Contoh", "description": "Fiktif", "category": "phishing", "department": "it",
        }, cookie)
        self.assertEqual(result["statusCode"], 201)
        self.assertEqual(json.loads(result["body"]), {"id": incident})
        self.assertEqual(upstream.call_args.args[2]["department"], "finance")
