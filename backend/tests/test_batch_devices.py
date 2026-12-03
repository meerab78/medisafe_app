from datetime import datetime, timedelta, timezone

from app.database.connection import get_db
from app.main import app
from app.repositories import device_repository
from app.services import job_service

DEVICES_URL = "/devices"
REGISTER_URL = "/auth/register"
LOGIN_URL = "/auth/login"


def get_auth_headers(client):
    user_data = {
        "full_name": "Test User",
        "email": "test@example.com",
        "password": "test12345",
        "timezone": "Asia/Karachi",
    }
    client.post(REGISTER_URL, json=user_data)
    response = client.post(
        LOGIN_URL, json={"email": "test@example.com", "password": "test12345"}
    )
    return {"Authorization": "Bearer " + response.json()["data"]["access_token"]}


def register(client, headers, token, app_version=None):
    body = {"fcm_token": token, "platform": "android"}
    if app_version is not None:
        body["app_version"] = app_version
    return client.post(DEVICES_URL, json=body, headers=headers)


def test_register_saves_app_version_and_last_seen(client):
    headers = get_auth_headers(client)
    response = register(client, headers, "token-aaaaaaaaaa", "1.2.0")
    data = response.json()["data"]

    assert response.status_code == 200
    assert data["app_version"] == "1.2.0"
    assert data["last_seen_at"] is not None


def test_register_again_updates_the_version(client):
    headers = get_auth_headers(client)
    register(client, headers, "token-aaaaaaaaaa", "1.0.0")
    response = register(client, headers, "token-aaaaaaaaaa", "1.1.0")

    assert response.json()["data"]["app_version"] == "1.1.0"

    devices = client.get(DEVICES_URL, headers=headers).json()["data"]
    assert len(devices) == 1


def test_register_without_version_keeps_the_old_version(client):
    headers = get_auth_headers(client)
    register(client, headers, "token-aaaaaaaaaa", "1.0.0")
    response = register(client, headers, "token-aaaaaaaaaa")

    assert response.json()["data"]["app_version"] == "1.0.0"


def test_old_devices_are_removed_by_the_job(client):
    headers = get_auth_headers(client)
    register(client, headers, "token-old-aaaaaaaa")
    register(client, headers, "token-new-aaaaaaaa")

    db_generator = app.dependency_overrides[get_db]()
    db = next(db_generator)

    # Pretend the old phone was last seen 61 days ago
    old_device = device_repository.get_device_by_token(db, "token-old-aaaaaaaa")
    old_device.last_seen_at = datetime.now(timezone.utc) - timedelta(days=61)
    db.commit()

    removed = job_service.remove_old_devices(db)
    db_generator.close()

    assert removed == 1
    devices = client.get(DEVICES_URL, headers=headers).json()["data"]
    assert len(devices) == 1