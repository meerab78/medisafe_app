from datetime import datetime, timedelta, timezone

import jwt

from app.core.config import settings
from app.core.security import create_access_token
from app.database.connection import get_db
from app.main import app
from app.models.login_attempt_model import LoginAttempt
from app.services import auth_service

REGISTER_URL = "/auth/register"
LOGIN_URL = "/auth/login"
LOGOUT_URL = "/auth/logout"
PROFILE_URL = "/users/me"
PASSWORD_URL = "/users/me/password"
HISTORY_URL = "/history"
LOCK_MESSAGE = "Too many login attempts. Please try again in 15 minutes."


def register(client, email="test@example.com"):
    user_data = {
        "full_name": "Test User",
        "email": email,
        "password": "test12345",
        "timezone": "Asia/Karachi",
    }
    return client.post(REGISTER_URL, json=user_data)


def login(client, email="test@example.com", password="test12345"):
    return client.post(LOGIN_URL, json={"email": email, "password": password})


def login_headers(client, email="test@example.com"):
    register(client, email)
    token = login(client, email).json()["data"]["access_token"]
    return {"Authorization": "Bearer " + token}


def get_user_id(client, headers):
    return client.get(PROFILE_URL, headers=headers).json()["data"]["id"]


def fail_login(client, email="test@example.com", times=1):
    last = None
    for number in range(times):
        last = login(client, email, "wrong-password")
    return last


# ---------------- Login response ----------------


def test_login_returns_user_and_expiry(client):
    register(client)
    response = login(client)
    data = response.json()["data"]

    assert response.status_code == 200
    assert data["access_token"] != ""
    assert data["token_type"] == "bearer"
    assert data["user"]["email"] == "test@example.com"
    assert data["user"]["timezone"] == "Asia/Karachi"
    assert data["expires_at"] != ""


# ---------------- Token version ----------------


def test_password_change_ends_old_sessions_and_gives_a_new_token(client):
    old_headers = login_headers(client)

    change = client.put(
        PASSWORD_URL,
        json={"current_password": "test12345", "new_password": "newpass12345"},
        headers=old_headers,
    )
    new_token = change.json()["data"]["access_token"]
    new_headers = {"Authorization": "Bearer " + new_token}

    assert change.status_code == 200
    assert client.get(PROFILE_URL, headers=old_headers).status_code == 401
    assert client.get(PROFILE_URL, headers=new_headers).status_code == 200
    assert login(client, password="newpass12345").status_code == 200


def test_logout_all_devices_stops_the_token(client):
    headers = login_headers(client)

    response = client.post(LOGOUT_URL, json={"all_devices": True}, headers=headers)

    assert response.status_code == 200
    assert response.json()["message"] == "Logged out successfully"
    assert client.get(PROFILE_URL, headers=headers).status_code == 401


def test_normal_logout_keeps_the_token_valid(client):
    headers = login_headers(client)

    without_body = client.post(LOGOUT_URL, headers=headers)
    with_false = client.post(LOGOUT_URL, json={"all_devices": False}, headers=headers)

    assert without_body.status_code == 200
    assert with_false.status_code == 200
    assert client.get(PROFILE_URL, headers=headers).status_code == 200


def test_login_works_again_after_logout_all_devices(client):
    headers = login_headers(client)
    client.post(LOGOUT_URL, json={"all_devices": True}, headers=headers)

    response = login(client)
    new_headers = {"Authorization": "Bearer " + response.json()["data"]["access_token"]}

    assert response.status_code == 200
    assert client.get(PROFILE_URL, headers=new_headers).status_code == 200


def test_old_token_without_a_version_still_works(client):
    headers = login_headers(client)
    user_id = get_user_id(client, headers)

    # A token made before token versions existed has no "ver" field
    payload = {
        "sub": str(user_id),
        "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
    }
    token = jwt.encode(payload, settings.secret_key, algorithm=settings.algorithm)
    old_style = {"Authorization": "Bearer " + token}

    assert client.get(PROFILE_URL, headers=old_style).status_code == 200


def test_token_with_the_wrong_version_is_rejected(client):
    headers = login_headers(client)
    user_id = get_user_id(client, headers)

    token = create_access_token(user_id, 5)
    wrong = {"Authorization": "Bearer " + token}

    assert client.get(PROFILE_URL, headers=wrong).status_code == 401


# ---------------- Login limit ----------------


def test_five_wrong_passwords_lock_the_login(client):
    register(client)

    for number in range(5):
        assert login(client, password="wrong-password").status_code == 401

    response = login(client, password="wrong-password")
    body = response.json()

    assert response.status_code == 429
    assert body["success"] is False
    assert body["message"] == LOCK_MESSAGE


def test_correct_password_is_blocked_while_locked(client):
    register(client)
    fail_login(client, times=5)

    response = login(client)

    assert response.status_code == 429
    assert response.json()["message"] == LOCK_MESSAGE


def test_another_email_is_not_locked(client):
    register(client, "test@example.com")
    register(client, "other@example.com")
    fail_login(client, "test@example.com", times=5)

    response = login(client, "other@example.com")

    assert response.status_code == 200


def test_a_correct_login_clears_the_failed_attempts(client):
    register(client)
    fail_login(client, times=4)
    assert login(client).status_code == 200

    # The counter starts again from zero
    for number in range(4):
        assert login(client, password="wrong-password").status_code == 401
    assert login(client).status_code == 200


def test_unknown_email_is_limited_in_the_same_way(client):
    fail_login(client, "nobody@example.com", times=5)

    response = login(client, "nobody@example.com")

    assert response.status_code == 429
    assert response.json()["message"] == LOCK_MESSAGE


def test_old_failed_attempts_do_not_count(client):
    register(client)

    # Five failed attempts from 2 hours ago
    db_generator = app.dependency_overrides[get_db]()
    db = next(db_generator)
    two_hours_ago = datetime.now(timezone.utc) - timedelta(hours=2)
    for number in range(5):
        attempt = LoginAttempt(
            email="test@example.com", ip_address="testclient", created_at=two_hours_ago
        )
        db.add(attempt)
    db.commit()
    db_generator.close()

    response = login(client, password="wrong-password")

    assert response.status_code == 401


def test_one_address_cannot_try_many_emails(client, monkeypatch):
    monkeypatch.setattr(auth_service, "MAX_FAILED_PER_IP", 3)

    fail_login(client, "a@example.com", times=1)
    fail_login(client, "b@example.com", times=1)
    fail_login(client, "c@example.com", times=1)
    response = login(client, "d@example.com", "wrong-password")

    assert response.status_code == 429


# ---------------- History fields ----------------


def test_history_shows_dosage_amount_and_local_time(client):
    headers = login_headers(client)
    body = {
        "name": "History Med",
        "dosage": "250 mg",
        "medication_type": "pill",
        "schedule": {
            "schedule_type": "daily",
            "times": [{"time_of_day": "00:00", "dose_amount": 2}],
        },
    }
    client.post("/medications/with-schedule", json=body, headers=headers)
    # Opening Today creates the dose
    client.get("/doses/today", headers=headers)

    response = client.get(HISTORY_URL, headers=headers)
    doses = response.json()["data"]["doses"]

    assert response.status_code == 200
    assert len(doses) == 1
    assert doses[0]["dosage"] == "250 mg"
    assert doses[0]["dose_amount"] == 2
    assert doses[0]["time_of_day"] == "00:00:00"