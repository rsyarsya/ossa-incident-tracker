import json
import subprocess
import unittest
from unittest.mock import patch

from track_b import verify_b4


class TrackBRecoveryTest(unittest.TestCase):
    def test_ec2_rejects_wrong_network_before_recovery(self):
        api_networks = {"reporting": {"Aliases": ["api"]}}
        with (
            patch.object(verify_b4, "run", return_value=json.dumps(api_networks)),
            patch.object(verify_b4, "verify_recovery") as recover,
        ):
            with self.assertRaisesRegex(RuntimeError, "different-network"):
                verify_b4.verify_ec2("different-network")

        recover.assert_not_called()

    def test_failed_recreation_restarts_original_and_deletes_probe(self):
        baseline = {
            "totalOpen": 1,
            "bySeverity": {"unassessed": 1, "low": 0, "medium": 0, "high": 0},
        }
        probe = {"id": "probe", "status": "investigating", "severity": "high"}
        changed_report = {
            "totalOpen": 2,
            "bySeverity": {**baseline["bySeverity"], "high": 1},
        }
        recreate = ["recreate-api"]
        failure = subprocess.CalledProcessError(1, recreate)

        with (
            patch.object(verify_b4, "running_id", side_effect=["original", "reporting"]),
            patch.object(verify_b4, "run", side_effect=[
                "sha256:image ossa:release", "[]", "", "false", failure, "original", "",
            ]) as run,
            patch.object(verify_b4, "call", side_effect=[
                baseline, probe, probe, {"items": [probe]}, changed_report, {"detail": "offline"}, None,
            ]) as call,
            patch.object(verify_b4, "request", return_value=(200, {"items": []})) as request,
        ):
            with self.assertRaises(subprocess.CalledProcessError):
                verify_b4.verify_recovery("api", "reporting", ["fallback-deploy"], recreate)

        run.assert_any_call(["docker", "start", "original"])
        request.assert_called_once_with("GET", "/incidents")
        call.assert_called_with("DELETE", "/incidents/probe", 204)
