"""Verify B4 against a running Track B demo."""
import argparse
import json
from pathlib import Path
import subprocess
import time
from urllib.error import URLError

from track_b.verify_b1 import URL, request

COMPOSE_FILE = Path(__file__).with_name("compose.yaml")
EC2_RUNNER = Path(__file__).with_name("deploy") / "run_ec2.sh"
REPORT_URL = "http://127.0.0.1:8012"
REPORT_PATH = "/reports/triage"


def run(args):
    return subprocess.run(args, check=True, stdout=subprocess.PIPE, text=True, timeout=90).stdout.strip()


def compose_container_name(compose, service):
    identifier = run([*compose, "ps", "-q", service])
    if not identifier or "\n" in identifier:
        raise RuntimeError(f"Expected one running {service} container in the demo project")
    return run(["docker", "inspect", "--format", "{{.Name}}", identifier]).lstrip("/")


def running_id(container):
    identifier, running = run(["docker", "inspect", "--format", "{{.Id}} {{.State.Running}}", container]).split()
    if running != "true":
        raise RuntimeError(f"Expected {container} to be running")
    return identifier


def call(method, path, expected, body=None, *, url=URL):
    status, payload = request(method, path, body, url=url)
    print(f"{method} {url}{path} -> HTTP {status}", flush=True)
    if status != expected:
        raise RuntimeError(f"{method} {path}: expected HTTP {expected}, got {status}")
    return payload


def recovered_report():
    deadline = time.monotonic() + 25
    while True:
        status, report = request("GET", REPORT_PATH, url=REPORT_URL)
        if status == 200:
            print(f"GET {REPORT_URL}{REPORT_PATH} -> HTTP 200", flush=True)
            return report
        if status != 503 or time.monotonic() >= deadline:
            raise RuntimeError(f"Reporting did not recover. Last HTTP status was {status}")
        time.sleep(1)


def snapshot(label, incidents, report):
    print(json.dumps({
        "phase": label,
        "incidents": [
            {key: row[key] for key in ("id", "status", "severity")} for row in incidents["items"]
        ],
        "triage": report,
    }), flush=True)


def verify_recovery(api, reporting, restart, recreate, *, db=None):
    api_before = running_id(api)
    reporting_before = running_id(reporting)
    db_before = running_id(db) if db else None
    image_id, image_reference = run([
        "docker", "inspect", "--format", "{{.Image}} {{.Config.Image}}", api_before,
    ]).split()
    repo_digests = json.loads(run([
        "docker", "image", "inspect", "--format", "{{json .RepoDigests}}", image_id,
    ])) or []
    if "@sha256:" in image_reference and image_reference not in repo_digests:
        raise RuntimeError("The running image does not match the expected registry digest")

    print(f"API before: {api_before}", flush=True)
    print(f"API image: {image_reference} ({image_id})", flush=True)
    baseline = call("GET", REPORT_PATH, 200, url=REPORT_URL)
    probe = call("POST", "/incidents", 201, {
        "title": "Uji persistensi B4",
        "description": "Insiden fiktif untuk uji pembuatan ulang container",
        "department": "it",
        "category": "other",
    })
    probe_path = f"/incidents/{probe['id']}"
    needs_restart = False
    try:
        changed = call("PATCH", probe_path, 200, {"status": "investigating", "severity": "high"})
        incidents_before = call("GET", "/incidents", 200)
        report_before = call("GET", REPORT_PATH, 200, url=REPORT_URL)
        expected_report = {
            "totalOpen": baseline["totalOpen"] + 1,
            "bySeverity": {**baseline["bySeverity"], "high": baseline["bySeverity"]["high"] + 1},
        }
        if changed not in incidents_before["items"] or report_before != expected_report:
            raise RuntimeError("The incident and the updated triage count must both exist before stopping the API")
        snapshot("before", incidents_before, report_before)

        needs_restart = True
        run(["docker", "stop", api_before])
        if run(["docker", "inspect", "--format", "{{.State.Running}}", api_before]) != "false":
            raise RuntimeError("The API container did not stop")
        offline = call("GET", REPORT_PATH, 503, url=REPORT_URL)
        print(json.dumps({"phase": "offline", "response": offline}), flush=True)

        run(recreate)
        needs_restart = False
        api_after = running_id(api)
        actual_image = run(["docker", "inspect", "--format", "{{.Image}} {{.Config.Image}}", api_after])
        print(f"API after: {api_after}", flush=True)
        print(f"API image after: {actual_image}", flush=True)
        if api_before == api_after or actual_image != f"{image_id} {image_reference}":
            raise RuntimeError("Expected a different API container running the original image")
        if reporting_before != running_id(reporting):
            raise RuntimeError("Reporting must remain running in its original container")
        if db and db_before != running_id(db):
            raise RuntimeError("MySQL must remain running in its original container")

        incidents_after = call("GET", "/incidents", 200)
        report_after = recovered_report()
        snapshot("after", incidents_after, report_after)
        if incidents_before != incidents_after or report_before != report_after:
            raise RuntimeError("Incident data or triage counts changed after the container was recreated")
    finally:
        if needs_restart:
            original = run(["docker", "container", "ls", "-aq", "--no-trunc", "--filter", f"id={api_before}"])
            if original == api_before:
                run(["docker", "start", api_before])
            else:
                run(restart)
            wait_for_api()
        call("DELETE", probe_path, 204)

    if recovered_report() != baseline:
        raise RuntimeError("Reporting did not return to its baseline after probe cleanup")
    print("PASS: same image, new API container, incidents persisted, and Reporting recovered from HTTP 503", flush=True)


def wait_for_api():
    deadline = time.monotonic() + 25
    while True:
        try:
            status, _ = request("GET", "/incidents")
            if status == 200:
                return
        except URLError:
            pass
        if time.monotonic() >= deadline:
            raise RuntimeError("The Incident API was unavailable after restarting")
        time.sleep(1)


def verify_ec2(network):
    api = "ossa-track-b-api"
    reporting = "ossa-track-b-reporting"
    inspect_networks = ["docker", "inspect", "--format", "{{json .NetworkSettings.Networks}}"]
    api_network = json.loads(run([*inspect_networks, api])).get(network, {})
    reporting_networks = json.loads(run([*inspect_networks, reporting]))
    if "api" not in (api_network.get("Aliases") or []) or network not in reporting_networks:
        raise RuntimeError(f"Expected both demo containers and the API alias on Docker network {network}")

    reference = run(["docker", "inspect", "--format", "{{.Config.Image}}", api])
    deploy = ["bash", str(EC2_RUNNER), reference, network]
    verify_recovery(api, reporting, deploy, deploy)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--project", help="Compose project that contains only demo data")
    target.add_argument("--ec2", help="Reporting Docker network on the Track B demo EC2 instance")
    args = parser.parse_args()
    if args.project:
        print(f"Compose project: {args.project}", flush=True)
        compose = ["docker", "compose", "-p", args.project, "-f", str(COMPOSE_FILE)]
        up = [*compose, "up", "-d", "--no-build", "--pull", "never", "--no-deps", "--wait"]
        verify_recovery(
            compose_container_name(compose, "api"),
            compose_container_name(compose, "reporting"),
            [*up, "api"],
            [*up, "--force-recreate", "api"],
            db=compose_container_name(compose, "db"),
        )
    else:
        print(f"EC2 reporting network: {args.ec2}", flush=True)
        verify_ec2(args.ec2)
