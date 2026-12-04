import json
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import Mock
from uuid import uuid4

from track_a.app import create_app
from track_a.db import Database
from track_a.tasks import Actor, TaskService


class TaskApiValidationTest(unittest.TestCase):
    def setUp(self):
        self.database = Mock()
        self.incident_id = str(uuid4())
        self.path = f"/incidents/{self.incident_id}/tasks"
        self.actor = Actor("rina", "Rina")
        tasks = TaskService(self.database, self.get_incident)
        self.client = create_app(task_service=tasks, task_actor=lambda: self.actor).test_client()

    def get_incident(self, incident_id):
        return {"status": "investigating"} if incident_id == self.incident_id else None

    def test_invalid_create_and_edit_payloads_are_rejected(self):
        self.assertEqual(self.client.post(self.path, json={"title": "invalid"}).status_code, 400)
        detail = f"{self.path}/{uuid4()}"
        self.assertEqual(self.client.patch(detail, json={"version": 1, "status": "wrong"}).status_code, 400)
        self.assertEqual(self.client.patch(detail, json={"version": 1, "status": "cancelled"}).status_code, 400)
        self.assertEqual(self.client.get(f"{self.path}?view=wrong").status_code, 400)

    def test_unknown_parent_returns_not_found_without_opening_database(self):
        self.assertEqual(self.client.get(f"/incidents/{uuid4()}/tasks").status_code, 404)

    def test_tasks_are_not_routed_without_integration_and_require_an_actor(self):
        self.assertEqual(create_app().test_client().get(self.path).status_code, 404)
        self.actor = None
        self.assertEqual(self.client.get(self.path).status_code, 403)


@unittest.skipUnless(os.environ.get("OSSA_TEST_MYSQL") == "1", "requires dedicated Track A MySQL schema")
class TaskMySQLTest(unittest.TestCase):
    def setUp(self):
        self.database = Database()
        self.incident_id = str(uuid4())
        self.other_incident = str(uuid4())
        self.path = f"/incidents/{self.incident_id}/tasks"
        self.rina = self.client("rina", "Rina")
        self.budi = self.client("budi", "Budi")

    def get_incident(self, incident_id):
        if incident_id in {self.incident_id, self.other_incident}:
            return {"status": "investigating"}
        return None

    def client(self, username, name, database=None):
        tasks = TaskService(database or self.database, self.get_incident)
        return create_app(task_service=tasks, task_actor=lambda: Actor(username, name)).test_client()

    def create(self, title="Periksa access point"):
        payload = {"requestId": str(uuid4()), "title": title, "assignee": "rina"}
        result = self.rina.post(self.path, json=payload)
        self.assertEqual(result.status_code, 201, result.get_data(as_text=True))
        return result.json, payload

    def test_duplicate_is_cancelled_then_archived_with_full_history(self):
        main, _ = self.create()
        task, _ = self.create("Duplikat")
        path = f"{self.path}/{task['id']}"
        self.assertEqual(self.rina.delete(path).status_code, 409)
        started = self.budi.patch(path, json={"version": 1, "status": "in_progress"})
        self.assertEqual(started.status_code, 200)
        cancelled = self.rina.patch(
            path, json={"version": 2, "status": "cancelled", "reason": "Duplikat"},
        )
        self.assertEqual(cancelled.status_code, 200)
        self.assertEqual(self.rina.delete(path).status_code, 204)
        self.assertEqual(self.rina.delete(path).status_code, 204)
        self.assertEqual(self.rina.patch(path, json={"version": 4, "title": "Edit"}).status_code, 409)
        active = self.rina.get(self.path).json["items"]
        archive = self.budi.get(f"{self.path}?view=archive").json["items"]
        self.assertEqual([item["id"] for item in active], [main["id"]])
        self.assertEqual([item["id"] for item in archive], [task["id"]])
        detail = self.budi.get(path).json
        self.assertEqual(detail["assignee"], "rina")
        history = detail["history"]
        self.assertEqual(
            [(event["fromStatus"], event["toStatus"], event["actorName"]) for event in history],
            [("open", "in_progress", "Budi"), ("in_progress", "cancelled", "Rina")],
        )
        self.assertTrue(all(event["changedAt"].endswith("Z") for event in history))
        self.assertEqual(history[-1]["reason"], "Duplikat")
        if output := os.environ.get("OSSA_TEST_EVIDENCE_DIR"):
            evidence = Path(output)
            evidence.mkdir(parents=True, exist_ok=True)
            lifecycle = {"active": active, "archive": archive, "detail": detail}
            (evidence / "A2-task-lifecycle.json").write_text(
                json.dumps(lifecycle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
            )
            (evidence / "A2-history.json").write_text(
                json.dumps(history, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
            )


    def test_idempotent_create_rejects_different_payload_and_wrong_parent(self):
        task, payload = self.create()
        replay = self.rina.post(self.path, json=payload)
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(replay.json["id"], task["id"])
        self.assertEqual(self.rina.post(self.path, json={**payload, "title": "Other"}).status_code, 409)
        self.assertEqual(
            self.rina.get(f"/incidents/{self.other_incident}/tasks/{task['id']}").status_code, 404,
        )

    def test_only_one_change_with_same_version_commits(self):
        task, _ = self.create()
        path = f"{self.path}/{task['id']}"
        with ThreadPoolExecutor(2) as pool:
            requests = [
                pool.submit(client.patch, path, json={"version": 1, "status": status})
                for client, status in ((self.rina, "in_progress"), (self.budi, "done"))
            ]
            results = sorted(call.result().status_code for call in requests)
        self.assertEqual(results, [200, 409])
        self.assertEqual(len(self.rina.get(path).json["history"]), 1)

    def test_status_write_rolls_back_when_mysql_cannot_insert_history(self):
        task, _ = self.create()
        path = f"{self.path}/{task['id']}"
        failed = self.client("budi", "Budi", HistoryFailureDatabase())
        self.assertEqual(failed.patch(path, json={"version": 1, "status": "done"}).status_code, 503)
        self.assertEqual(self.rina.get(path).json["status"], "open")
        self.assertEqual(self.rina.get(path).json["history"], [])


class HistoryFailureDatabase(Database):
    @contextmanager
    def cursor(self, **kwargs):
        with super().cursor(**kwargs) as actual:
            cursor = Mock(wraps=actual)

            def execute(statement, args=None):
                if statement.startswith("INSERT INTO task_status_history"):
                    args = (str(uuid4()), *args[1:])
                return actual.execute(statement, args)

            cursor.execute.side_effect = execute
            yield cursor
