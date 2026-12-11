"""Run against an isolated, freshly bootstrapped development database."""
import json
import os
import urllib.request
import urllib.error
from http.cookiejar import CookieJar

cookies = CookieJar()
client = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(cookies))


def call(path, method="GET", data=None, status=200, csrf=True, key=None):
    headers = {"Content-Type": "application/json"}
    if csrf:
        for cookie in cookies:
            if cookie.name == "XSRF-TOKEN":
                headers["X-XSRF-TOKEN"] = cookie.value
    if key:
        headers["Idempotency-Key"] = key
    body = None if data is None else json.dumps(data).encode()
    req = urllib.request.Request("http://127.0.0.1:8080" + path, body, headers, method=method)
    try:
        response = client.open(req, timeout=10)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        raw = response.read()
        assert response.status == status, (path, response.status, raw)
        call.headers = response.headers
        return json.loads(raw) if raw else None


def login():
    user = call("/api/auth/login", "POST", {"account": "manager", "password": os.environ["BOOTSTRAP_PASSWORD"]})
    assert user["system_role"] == "equipment_manager" and "password_hash" not in user
    assert call("/api/auth/me") == user
    return user


if __name__ == "__main__":
    assert call("/actuator/health")["status"] == "UP"
    assert call("/api/auth/me", status=401)["code"] == "AUTH_REQUIRED"
    call("/api/auth/csrf", status=204)
    before = {c.name: c.value for c in cookies}
    call("/api/auth/login", "POST", {"account": "manager", "password": "bad"}, 401)
    user = login()
    after = {c.name: c.value for c in cookies}
    for name in ("JSESSIONID", "XSRF-TOKEN"):
        assert before[name] != after[name]
    assert user in call("/api/accounts")
    assert call("/api/auth/logout", "POST", status=403, csrf=False)["code"] == "CSRF_INVALID"
    call("/api/auth/logout", "POST", status=204)
    call("/api/auth/me", status=401)
    print("Authentication smoke tests passed")
