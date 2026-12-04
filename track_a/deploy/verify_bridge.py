"""Verify the deployed Lambda bridge reaches Track A with the expected key."""
import argparse
import json
import os

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from track_a.service_auth import sign_request


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("function", help="Track A bridge name or ARN")
    args = parser.parse_args()
    key = os.environ.get("OSSA_TRACK_A_GATEWAY_KEY")
    if not key:
        parser.error("Set OSSA_TRACK_A_GATEWAY_KEY from the deployment environment.")

    lambda_client = boto3.client("lambda", region_name="us-east-1")
    method, path = "GET", "/health/ready"
    signed = sign_request(key, method, path, b"", "track-a-probe", "")
    for label, token, expected in (("unsigned", "", 403), ("signed", signed, 200)):
        try:
            response = lambda_client.invoke(
                FunctionName=args.function,
                Payload=json.dumps({"method": method, "path": path, "body": "", "token": token}).encode(),
            )
            with response["Payload"] as payload:
                result = json.load(payload)
        except (BotoCoreError, ClientError, OSError, ValueError, KeyError) as error:
            raise SystemExit(f"{label} bridge invocation failed ({type(error).__name__})") from None
        status = result.get("status") if isinstance(result, dict) else None
        if response.get("FunctionError") or status != expected:
            raise SystemExit(f"{label} bridge readiness returned {status}, expected {expected}")
        if expected == 200 and result.get("body") != {"status": "ready"}:
            raise SystemExit("Bridge returned 200 without confirming database readiness")
        print(f"{label} bridge readiness {status}")


if __name__ == "__main__":
    main()
