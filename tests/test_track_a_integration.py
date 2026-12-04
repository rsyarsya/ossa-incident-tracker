import io
import json
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import Mock, patch
from uuid import uuid4

from handler import lambda_handler
from track_a.app import create_app
from track_a.db import Database
from track_a.incidents import IncidentService
from track_a.service_auth import sign_request, verify_request
from track_a.tasks import Actor, TaskError, TaskService


class AuthenticationTest(unittest.TestCase):
    @patch.dict(os.environ, {
        "OSSA_TRACK_A_INTEGRATED": "1",
        "OSSA_TRACK_A_GATEWAY_KEY": "gateway-fixture",
        "OSSA_TRACK_A_INCIDENT_KEY": "incident-fixture",
        "OSSA_API_URL": "https://track-c.example.test",
    })
    def test_bridge_readiness_checks_signature_and_database_in_integrated_mode(self):
        database = Mock()
        client = create_app(database).test_client()
        path = "/health/ready"
        self.assertEqual(client.get(path).status_code, 403)
        wrong = sign_request("different-key", "GET", path, b"", "track-a-probe", "")
        self.assertEqual(client.get(path, headers={"X-Ossa-Service-Auth": wrong}).status_code, 403)
        database.check.assert_not_called()
        correct = sign_request("gateway-fixture", "GET", path, b"", "track-a-probe", "")
        response = client.get(path, headers={"X-Ossa-Service-Auth": correct})
        self.assertEqual((response.status_code, response.json), (200, {"status": "ready"}))
        database.check.assert_called_once()

    def test_signed_actor_query_body_and_time_cannot_be_changed(self):
        key = "integration-fixture"
        path = "/incidents/sample/tasks?view=archive"
        token = sign_request(key, "POST", path, b'{"a":1}', "budi", "Budi", now=100)
        self.assertEqual(
            verify_request(key, token, "POST", path, b'{"a":1}', now=159),
            ("budi", "Budi"),
        )
        for method, target, body, now in (
            ("GET", path, b'{"a":1}', 159),
            ("POST", path.replace("archive", "active"), b'{"a":1}', 159),
            ("POST", path, b'{"a":2}', 159),
            ("POST", path, b'{"a":1}', 161),
        ):
            self.assertIsNone(verify_request(key, token, method, target, body, now=now))

    @patch.dict(os.environ, {"INCIDENT_BUCKET": "test", "OSSA_TRACK_A_GUARD": "1",
                             "OSSA_TRACK_A_INCIDENT_KEY": "track-c-fixture"})
    def test_track_c_refuses_uncoordinated_mutations(self):
        incident_id = str(uuid4())
        path = f"/incidents/{incident_id}"
        s3 = Mock()

        def call(method, target, body="", headers=None):
            return lambda_handler(
                {"rawPath": target, "headers": headers or {}, "body": body,
                 "requestContext": {"http": {"method": method}}},
                None, s3=s3,
            )

        fields = '{"status":"resolved"}'
        self.assertEqual(call("PATCH", path, fields)["statusCode"], 403)
        self.assertEqual(call("DELETE", path)["statusCode"], 403)
        internal = "/internal" + path
        self.assertEqual(call("PATCH", internal, fields)["statusCode"], 403)
        s3.put_object.assert_not_called()
        s3.delete_object.assert_not_called()
        token = sign_request("track-c-fixture", "PATCH", internal, fields.encode(), "track-a", "")
        s3.get_object.return_value = {
            "Body": io.BytesIO(json.dumps({"id": incident_id, "status": "investigating"}).encode()),
            "ETag": '"test"',
        }
        result = call("PATCH", internal, fields, {"x-ossa-service-auth": token})
        self.assertEqual(result["statusCode"], 200)
        self.assertEqual(json.loads(result["body"])["status"], "resolved")
        self.assertEqual(s3.put_object.call_args.kwargs["IfMatch"], '"test"')


@unittest.skipUnless(os.environ.get("OSSA_TEST_MYSQL") == "1", "requires Track A database")
class IncidentOperationsTest(unittest.TestCase):
    def setUp(self):
        self.db = Database()
        self.id = str(uuid4())
        self.remote = {"id": self.id, "status": "investigating"}
        self.remote_calls = 0
        self.lose_response = False
        self.coordinator = IncidentService(self.db, self.read, self.mutate)
        self.tasks = TaskService(self.db, self.read, lock_incident=self.coordinator.guard_task)
        self.actor = Actor("rina", "Rina")

    def read(self, identifier):
        return self.remote.copy() if self.remote and identifier == self.id else None

    def mutate(self, method, identifier, fields):
        self.remote_calls += 1
        if method == "DELETE":
            self.remote = None
        else:
            self.remote.update(fields)
        if self.lose_response:
            self.lose_response = False
            raise TaskError(503, "track_c_unavailable")
        return self.read(identifier)

    def make_task(self):
        return self.tasks.create(
            self.id, self.actor, {"requestId": str(uuid4()), "title": "Uji Wi-Fi", "assignee": "rina"},
        )[0]

    def resolve(self):
        return self.coordinator.operate("resolve", self.id, {"status": "resolved"})

    def test_close_is_manual_and_open_tasks_are_reported(self):
        task = self.make_task()
        client = create_app(incident_service=self.coordinator, task_actor=lambda: self.actor).test_client()
        result = client.post(f"/incidents/{self.id}/resolve", json={"status": "resolved"})
        self.assertEqual(result.status_code, 409)
        self.assertEqual(result.json["openTasks"], [
            {"id": task["id"], "title": "Uji Wi-Fi", "status": "open"},
        ])
        self.tasks.update(self.id, task["id"], self.actor, {"version": 1, "status": "done"})
        self.assertEqual(self.remote["status"], "investigating")
        self.assertEqual(self.resolve()[0], 200)
        self.assertEqual(self.remote["status"], "resolved")

    def test_lost_response_keeps_create_blocked_and_reconciles_on_retry(self):
        self.lose_response = True
        with self.assertRaises(TaskError) as error:
            self.resolve()
        self.assertEqual(error.exception.status, 503)
        with self.assertRaises(TaskError) as error:
            self.make_task()
        self.assertEqual(error.exception.status, 409)
        self.assertEqual(self.resolve()[0], 200)
        self.assertEqual(self.remote_calls, 1)

    def test_incident_delete_refuses_archived_history_and_retries_empty_delete(self):
        self.lose_response = True
        with self.assertRaises(TaskError):
            self.coordinator.operate("delete", self.id, None)
        self.assertEqual(self.coordinator.operate("delete", self.id, None), (204, None))
        self.assertEqual(self.remote_calls, 1)

    def test_cannot_delete_incident_with_archived_task(self):
        task = self.make_task()
        self.tasks.update(self.id, task["id"], self.actor, {"version": 1, "status": "done"})
        self.tasks.archive(self.id, task["id"], self.actor)
        status, _ = self.coordinator.operate("delete", self.id, None)
        self.assertEqual(status, 409)
        self.assertEqual(self.remote_calls, 0)

    def test_create_and_close_serialize(self):
        start = Barrier(2)

        def write():
            start.wait()
            try:
                self.make_task()
                return 201
            except TaskError as error:
                return error.status

        def close():
            start.wait()
            return self.resolve()[0]

        with ThreadPoolExecutor(2) as pool:
            written = pool.submit(write)
            closed = pool.submit(close)
            self.assertIn((written.result(), closed.result()), {(201, 409), (409, 200)})
        if self.remote["status"] == "resolved":
            self.assertEqual(self.tasks.list(self.id, "active"), [])
