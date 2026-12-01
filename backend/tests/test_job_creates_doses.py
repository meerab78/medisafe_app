from datetime import timedelta

import pytest

from app.core.config import settings
from app.services import dose_service, notification_service
from app.utils.timezone_util import get_today_for_timezone

MEDICATIONS_URL = "/medications"
INVITE_URL = "/caregivers/invite"
INVITATIONS_URL = "/caregivers/invitations"
TODAY_URL = "/doses/today"
JOB_URL = "/internal/jobs/missed-doses"
REGISTER_URL = "/auth/register"
LOGIN_URL = "/auth/login"
TEST_SECRET = "test-secret"


@pytest.fixture(autouse=True)
def set_job_settings(monkeypatch):
    monkeypatch.setattr(settings, "cron_secret", TEST_SECRET)
    # Grace of 0 minutes: a dose at 00:00 is overdue at any time of the day
    monkeypatch.setattr(settings, "missed_dose_grace_minutes", 0)
    monkeypatch.setattr(settings, "fcm_enabled", False)


@pytest.fixture()
def push_calls(monkeypatch):
    calls = []

    def fake_send(db, user_id, title, body, data=None):
        call = {"user_id": user_id, "title": title, "body": body, "data": data}
        calls.append(call)
        return 1

    monkeypatch.setattr(notification_service, "send_push_to_user", fake_send)
    return calls


def get_missed_calls(push_calls):
    result = []
    for call in push_calls:
        if call["data"]["type"] == "missed_dose":
            result.append(call)
    return result


def get_headers_for(client, email, full_name="Test User"):
    user_data = {
        "full_name": full_name,
        "email": email,
        "password": "test12345",
        "timezone": "Asia/Karachi",
    }
    client.post(REGISTER_URL, json=user_data)
    login_data = {"email": email, "password": "test12345"}
    response = client.post(LOGIN_URL, json=login_data)
    token = response.json()["data"]["access_token"]
    return {"Authorization": "Bearer " + token}


def get_patient_headers(client):
    return get_headers_for(client, "test@example.com", "Test User")


def get_caregiver_headers(client):
    return get_headers_for(client, "caregiver@example.com", "Care Giver")


def setup_accepted_link(client):
    patient_headers = get_patient_headers(client)
    caregiver_headers = get_caregiver_headers(client)

    body = {"email": "caregiver@example.com"}
    created = client.post(INVITE_URL, json=body, headers=patient_headers)
    link_id = created.json()["data"]["id"]

    accept_url = INVITATIONS_URL + "/" + str(link_id) + "/accept"
    client.put(accept_url, headers=caregiver_headers)
    return patient_headers, caregiver_headers


def add_medication_with_schedule(client, headers, time_text, start_date=None):
    body = {
        "name": "Alarm Med",
        "dosage": "500 mg",
        "medication_type": "pill",
        "schedule": {
            "schedule_type": "daily",
            "times": [{"time_of_day": time_text, "dose_amount": 1}],
        },
    }
    if start_date is not None:
        body["start_date"] = start_date
    response = client.post(MEDICATIONS_URL + "/with-schedule", json=body, headers=headers)
    return response.json()["data"]["medication"]["id"]


def run_job(client):
    return client.post(JOB_URL, headers={"X-Cron-Secret": TEST_SECRET})


def get_today(client, headers):
    response = client.get(TODAY_URL, headers=headers)
    return response.json()["data"]


def test_job_creates_doses_for_a_user_who_never_opened_the_app(client, push_calls):
    patient_headers, caregiver_headers = setup_accepted_link(client)
    # The patient adds a medicine but never opens the Today screen
    add_medication_with_schedule(client, patient_headers, "00:00")

    response = run_job(client)
    data = response.json()["data"]
    missed_calls = get_missed_calls(push_calls)

    assert response.status_code == 200
    assert data["missed_count"] == 1
    assert data["alerts_sent"] == 1
    assert len(missed_calls) == 1
    assert "Alarm Med" in missed_calls[0]["body"]

    # The patient now sees the missed dose
    today = get_today(client, patient_headers)
    assert today["total"] == 1
    assert today["missed"] == 1


def test_a_later_dose_is_created_but_stays_pending(client, monkeypatch):
    monkeypatch.setattr(settings, "missed_dose_grace_minutes", 60)
    patient_headers = get_patient_headers(client)
    add_medication_with_schedule(client, patient_headers, "23:59")

    response = run_job(client)

    assert response.json()["data"]["missed_count"] == 0
    today = get_today(client, patient_headers)
    assert today["total"] == 1
    assert today["pending"] == 1


def test_running_the_job_twice_creates_doses_only_once(client):
    patient_headers = get_patient_headers(client)
    add_medication_with_schedule(client, patient_headers, "00:00")

    first = run_job(client)
    second = run_job(client)

    assert first.json()["data"]["missed_count"] == 1
    assert second.json()["data"]["missed_count"] == 0
    assert get_today(client, patient_headers)["total"] == 1


def test_inactive_medication_gets_no_doses(client):
    patient_headers = get_patient_headers(client)
    medication_id = add_medication_with_schedule(client, patient_headers, "00:00")
    client.delete(MEDICATIONS_URL + "/" + str(medication_id), headers=patient_headers)

    response = run_job(client)

    assert response.json()["data"]["missed_count"] == 0
    assert get_today(client, patient_headers)["total"] == 0


def test_medication_that_starts_tomorrow_gets_no_doses(client):
    patient_headers = get_patient_headers(client)
    tomorrow = get_today_for_timezone("Asia/Karachi") + timedelta(days=1)
    add_medication_with_schedule(
        client, patient_headers, "00:00", start_date=tomorrow.isoformat()
    )

    response = run_job(client)

    assert response.json()["data"]["missed_count"] == 0
    assert get_today(client, patient_headers)["total"] == 0


def test_a_dose_creation_error_does_not_break_the_job(client, monkeypatch):
    def broken_generate(db, user, day):
        raise RuntimeError("could not create doses")

    monkeypatch.setattr(dose_service, "generate_doses_for_day", broken_generate)

    patient_headers = get_patient_headers(client)
    add_medication_with_schedule(client, patient_headers, "00:00")

    response = run_job(client)

    assert response.status_code == 200
    assert response.json()["data"]["missed_count"] == 0