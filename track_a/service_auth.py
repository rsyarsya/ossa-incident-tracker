import base64
import binascii
import hashlib
import hmac
import json
import time


AUTH_HEADER = "X-Ossa-Service-Auth"


def _signature(key, method, path, body, claims):
    message = json.dumps(
        [method, path, hashlib.sha256(body).hexdigest(), *claims],
        separators=(",", ":"),
    ).encode()
    return hmac.new(key.encode(), message, hashlib.sha256).hexdigest()


def sign_request(key, method, path, body, username, name, *, now=None):
    claims = [int(time.time()) if now is None else int(now), username, name]
    signature = _signature(key, method, path, body, claims)
    return base64.urlsafe_b64encode(json.dumps([*claims, signature]).encode()).decode()


def verify_request(key, token, method, path, body, *, now=None):
    if not key or not isinstance(token, str) or not token or len(token) > 4096:
        return None
    try:
        timestamp, username, name, signature = json.loads(
            base64.b64decode(token, altchars=b"-_", validate=True),
        )
    except (ValueError, TypeError, RecursionError, binascii.Error):
        return None
    if (
        type(timestamp) is not int
        or abs((time.time() if now is None else now) - timestamp) > 60
        or not isinstance(username, str) or not 1 <= len(username) <= 100
        or not isinstance(name, str) or len(name) > 120
        or not isinstance(signature, str) or len(signature) != 64
    ):
        return None
    expected = _signature(key, method, path, body, [timestamp, username, name])
    if hmac.compare_digest(signature.encode(), expected.encode()):
        return username, name
    return None
