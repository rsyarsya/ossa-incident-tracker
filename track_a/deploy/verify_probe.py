import json
import subprocess
from datetime import datetime, timezone
from time import sleep
from urllib.error import URLError
from urllib.request import Request, urlopen
from uuid import uuid4

from track_a.db import Database


BASE_URL = "http://127.0.0.1:8000"
SERVICE = "ossa-track-a"


def api(path, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    request = Request(BASE_URL + path, data, {"Content-Type": "application/json"})
    with urlopen(request, timeout=6) as response:
        return response.status, json.load(response)


def require_ready():
    for _ in range(15):
        try:
            if api("/health/ready")[0] == 200:
                return
        except URLError:
            sleep(1)
    raise RuntimeError("Track A readiness did not return 200")


def main_pid():
    return subprocess.check_output(
        ["systemctl", "show", SERVICE, "--property=MainPID", "--value"],
        text=True,
    ).strip()


def main():
    print(datetime.now(timezone.utc).isoformat(), flush=True)
    require_ready()
    before_pid = main_pid()
    value = f"ossa-track-a-{uuid4()}"
    status, created = api("/_probe", {"value": value})
    if status != 201 or created["value"] != value:
        raise RuntimeError("Unexpected create response")
    print(f"POST {status} {json.dumps(created)}", flush=True)

    subprocess.run(["systemctl", "restart", SERVICE], check=True)
    require_ready()
    after_pid = main_pid()
    if before_pid == after_pid or after_pid == "0":
        raise RuntimeError("The service did not restart")
    print(f"systemd MainPID {before_pid} -> {after_pid}", flush=True)

    status, read = api(f"/_probe/{created['id']}")
    if status != 200 or read != created:
        raise RuntimeError("The restarted service returned a different row")
    print(f"GET {status} {json.dumps(read)}", flush=True)

    with Database().cursor() as cursor:
        cursor.execute("SELECT id, value FROM connectivity_probe WHERE id = %s", (created["id"],))
        row = cursor.fetchone()
        cursor.execute("SHOW SESSION STATUS LIKE 'Ssl_cipher'")
        cipher = cursor.fetchone()["Value"]
    if row != created or not cipher:
        raise RuntimeError("Independent SQL read did not match or TLS was inactive")
    print(f"SQL {json.dumps(row)}", flush=True)
    print(f"TLS {cipher}", flush=True)


if __name__ == "__main__":
    main()
