"""Read private credentials and verify the existing Web proxy without logging them."""
import os
import sys

import httpx


def ready():
    # Exit 75 only before any password login. Retrying credential-bearing
    # probes would consume the deliberate per-account login attempt limit.
    try:
        with httpx.Client(base_url="http://web", timeout=5, trust_env=False) as client:
            for path in ("http://d-api:3104/healthz", "http://m1-api:3101/healthz", "/api/m3/v1/context"):
                client.get(path).raise_for_status()
    except Exception:
        print("Waiting for API startup and the Web proxy.", file=sys.stderr)
        return False
    return True


def verify():
    with httpx.Client(base_url="http://web", timeout=10, trust_env=False, follow_redirects=False) as client:
        auth_prefix = "/api/d/api/v1/auth"
        context = client.get(auth_prefix + "/context")
        context.raise_for_status()
        if context.json().get("mode") != "password":
            raise ValueError("Expected D-01 password mode")
        response = client.post(auth_prefix + "/login", json={
            "username": "stu-cs-01", "password": os.environ["D_DEMO_PASSWORD"],
        })
        response.raise_for_status()
        session = response.json()
        headers = {"Authorization": "Bearer " + session["accessToken"]}
        try:
            identity = client.get(auth_prefix + "/me", headers=headers)
            identity.raise_for_status()
            user = identity.json()
            if user["id"] != session["user"]["id"] or user["username"] != "stu-cs-01":
                raise ValueError("Unexpected D-01 identity")
            if "repair:report" not in user["permissions"]:
                raise ValueError("Missing repair permission")
            for path in ("/api/m1/api/v1/reservations", "/api/m2/v1/applications",
                         "/api/m3/v1/me", "/api/m3/v1/rooms", "/api/m3/v1/work-orders"):
                response = client.get(path, headers=headers)
                response.raise_for_status()
                if not isinstance(response.json(), dict):
                    raise ValueError("Expected a JSON business response")
        finally:
            client.post(auth_prefix + "/logout", headers=headers).raise_for_status()
        if client.get(auth_prefix + "/me", headers=headers).status_code != 401:
            raise ValueError("Logout did not revoke the session")



if __name__ == "__main__":
    if not ready():
        sys.exit(75)
    try:
        verify()
    except Exception:
        # HTTP errors can carry credential-bearing request objects. Keep all
        # bodies, headers, URLs, and driver details out of deployment output.
        print("Waiting for password login, session revocation and M1/M2/M3 business access.", file=sys.stderr)
        sys.exit(1)
    print("Formal D-01 staging login, M1/M2/M3 business access and session revocation verified.")
