import unittest
from unittest.mock import Mock

from pymysql import OperationalError

from track_a.app import create_app


class ProbeTest(unittest.TestCase):
    def setUp(self):
        self.database = Mock()
        self.client = create_app(self.database, probe_enabled=True).test_client()

    def test_readiness_reports_database_failure(self):
        self.database.check.return_value = None
        self.assertEqual(self.client.get("/health/ready").status_code, 200)
        self.database.check.side_effect = OperationalError(2003, "private DB host")
        response = self.client.get("/health/ready")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json, {"error": "database_unavailable"})

    def test_probe_preserves_id_and_value_across_app_instances(self):
        persisted = {}
        self.database.insert_probe.side_effect = persisted.__setitem__
        self.database.get_probe.side_effect = persisted.get
        created = self.client.post("/_probe", json={"value": "track-a smoke"})
        self.assertEqual(created.status_code, 201)

        restarted = create_app(self.database, probe_enabled=True).test_client()
        result = restarted.get(f"/_probe/{created.json['id']}")
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json, {"id": created.json["id"], "value": "track-a smoke"})

    def test_probe_is_disabled_by_default_and_for_non_loopback_clients(self):
        client = create_app(self.database, probe_enabled=False).test_client()
        self.assertEqual(client.post("/_probe", json={"value": "test"}).status_code, 404)
        self.assertEqual(
            self.client.post(
                "/_probe", json={"value": "test"},
                environ_overrides={"REMOTE_ADDR": "10.88.1.25"},
            ).status_code,
            404,
        )

    def test_probe_rejects_invalid_value(self):
        self.assertEqual(self.client.post("/_probe", json={"value": []}).status_code, 400)
        self.assertEqual(self.client.post("/_probe", json={"value": " "}).status_code, 400)
        self.assertEqual(self.client.post("/_probe", json={"value": "a" * 256}).status_code, 400)
