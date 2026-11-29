"""KI-05 token revocation and KI-27 MFA enrolment/activation."""
import uuid

import pyotp

PASSWORD = "Gotham@2026"


def _register(client, email=None):
    email = email or f"mfa-{uuid.uuid4().hex[:8]}@gotham-demo.in"
    r = client.post("/api/v1/auth/register", json={
        "email": email, "password": PASSWORD, "full_name": "MFA Tester",
        "organization_code": "VEGA-DEMO", "role": "analyst",
    })
    assert r.status_code == 200, r.text
    return email, {"Authorization": f"Bearer {r.json()['access_token']}"}


def _login(client, email, totp=None):
    body = {"email": email, "password": PASSWORD}
    if totp is not None:
        body["totp"] = totp
    return client.post("/api/v1/auth/login", json=body)


# --------------------------------------------------------------- MFA (KI-27)

def test_mfa_enrolment_requires_the_password(client):
    email, headers = _register(client)
    r = client.post("/api/v1/auth/mfa/enroll", json={"password": "wrong"},
                    headers=headers)
    assert r.status_code == 401
    status = client.get("/api/v1/auth/mfa", headers=headers).json()
    assert status == {"mfa_enabled": False, "enrolled": False}


def test_mfa_is_unreachable_until_a_code_confirms_the_secret(client):
    email, headers = _register(client)
    enrolled = client.post("/api/v1/auth/mfa/enroll", json={"password": PASSWORD},
                           headers=headers)
    assert enrolled.status_code == 200, enrolled.text
    body = enrolled.json()
    assert body["secret"] and body["otpauth_uri"].startswith("otpauth://totp/")
    assert body["mfa_enabled"] is False

    # Staged, not active: password alone still signs in.
    assert _login(client, email).status_code == 200

    bad = client.post("/api/v1/auth/mfa/activate", json={"code": "000000"}, headers=headers)
    assert bad.status_code == 400

    code = pyotp.TOTP(body["secret"]).now()
    activated = client.post("/api/v1/auth/mfa/activate", json={"code": code}, headers=headers)
    assert activated.status_code == 200, activated.text
    assert activated.json() == {"mfa_enabled": True, "enrolled": True}


def test_mfa_enforced_at_login_once_active(client):
    email, headers = _register(client)
    secret = client.post("/api/v1/auth/mfa/enroll", json={"password": PASSWORD},
                         headers=headers).json()["secret"]
    code = pyotp.TOTP(secret).now()
    assert client.post("/api/v1/auth/mfa/activate", json={"code": code},
                       headers=headers).status_code == 200

    no_code = _login(client, email)
    assert no_code.status_code == 401
    assert "MFA required" in no_code.json()["detail"]

    wrong = _login(client, email, totp="000000")
    assert wrong.status_code == 401

    good = _login(client, email, totp=pyotp.TOTP(secret).now())
    assert good.status_code == 200, good.text

    # A token minted before activation still works until it is revoked or expires.
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 200


def test_mfa_disable_needs_a_current_code(client):
    email, headers = _register(client)
    secret = client.post("/api/v1/auth/mfa/enroll", json={"password": PASSWORD},
                         headers=headers).json()["secret"]
    code = pyotp.TOTP(secret).now()
    client.post("/api/v1/auth/mfa/activate", json={"code": code}, headers=headers)

    assert client.post("/api/v1/auth/mfa/disable", json={"code": "000000"},
                       headers=headers).status_code == 400
    disabled = client.post("/api/v1/auth/mfa/disable",
                           json={"code": pyotp.TOTP(secret).now()}, headers=headers)
    assert disabled.status_code == 200
    assert disabled.json() == {"mfa_enabled": False, "enrolled": False}
    assert _login(client, email).status_code == 200


def test_activation_without_enrolment_is_refused(client):
    _, headers = _register(client)
    r = client.post("/api/v1/auth/mfa/activate", json={"code": "123456"}, headers=headers)
    assert r.status_code == 400


# ------------------------------------------------------- token revocation (KI-05)

def test_logout_revokes_the_presented_token(client):
    email, headers = _register(client)
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 200
    out = client.post("/api/v1/auth/logout", headers=headers)
    assert out.status_code == 200
    assert out.json()["token_revoked"] is True
    # Replaying the revoked token is refused, not merely ignored.
    replay = client.get("/api/v1/auth/me", headers=headers)
    assert replay.status_code == 401
    assert "revoked" in replay.json()["detail"].lower()


def test_revocation_is_scoped_to_one_token(client):
    email, headers = _register(client)
    first = client.get("/api/v1/auth/me", headers=headers)
    assert first.status_code == 200
    second_login = _login(client, email)
    assert second_login.status_code == 200
    second = {"Authorization": f"Bearer {second_login.json()['access_token']}"}

    client.post("/api/v1/auth/logout", headers=headers)
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
    assert client.get("/api/v1/auth/me", headers=second).status_code == 200
