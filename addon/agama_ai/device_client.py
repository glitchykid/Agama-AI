"""One bounded OAuth request in Blender's isolated Python helper."""

import http.client
import json
import re
import sys
from urllib.parse import urlencode

CLIENT = "agama-blender"
GRANT = "urn:ietf:params:oauth:grant-type:device_code"


def exchange(action, port, secret=""):
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("Invalid port")
    fields = {"client_id": CLIENT}
    if action == "start":
        path = "device-authorization"
        fields["scope"] = "model"
    elif action == "poll":
        path = "token"
        fields.update(grant_type=GRANT, device_code=secret)
    elif action == "revoke":
        path = "revoke_token"
        fields.update(token=secret, token_type_hint="access_token")
    else:
        raise ValueError("Unknown action")
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request(
            "POST",
            f"/account/oauth/{path}/",
            urlencode(fields),
            {"Content-Type": "application/x-www-form-urlencoded"},
        )
        response = conn.getresponse()
        body = response.read(8193)
        if len(body) > 8192:
            raise ValueError("Invalid response")
        if action == "revoke" and response.status == 200:
            return {"status": "revoked"}
        data = json.loads(body)
        if response.status != 200:
            error = data.get("error")
            return {
                "status": error
                if error
                in (
                    "authorization_pending",
                    "slow_down",
                    "access_denied",
                    "expired_token",
                )
                else "failed"
            }
        if action == "start":
            if (
                data["verification_uri"]
                != f"http://127.0.0.1:{port}/account/oauth/device/"
                or not re.fullmatch(r"[A-Za-z0-9-]{4,32}", data["user_code"])
                or not re.fullmatch(r"[A-Za-z0-9._~-]{16,256}", data["device_code"])
            ):
                raise ValueError("Invalid pairing")
            return {
                "status": "waiting",
                "user_code": data["user_code"],
                "device_code": data["device_code"],
                "interval": max(5, min(60, int(data.get("interval", 5)))),
                "expires": min(900, int(data["expires_in"])),
            }
        if (
            action == "poll"
            and data["token_type"].lower() == "bearer"
            and data["scope"] == "model"
            and re.fullmatch(r"[A-Za-z0-9]{24,128}", data["access_token"])
        ):
            return {
                "status": "connected",
                "token": data["access_token"],
                "expires": min(3600, int(data["expires_in"])),
            }
        raise ValueError("Invalid token response")
    finally:
        conn.close()


if __name__ == "__main__":
    try:
        result = exchange(sys.argv[1], **json.loads(sys.stdin.buffer.readline(1024)))
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
        result = {"status": "failed"}
    print(json.dumps(result))
