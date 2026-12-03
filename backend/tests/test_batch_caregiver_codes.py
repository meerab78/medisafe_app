from datetime import datetime, timedelta, timezone

from app.database.connection import get_db
from app.main import app
from app.models.caregiver_invite_code_model import CaregiverInviteCode

CODE_URL = "/caregivers/invite-code"
JOIN_URL = "/caregivers/join"
CAREGIVERS_URL = "/caregivers"
PATIENTS_URL = "/caregivers/patients"
REGISTER_URL = "/auth/register"
LOGIN_URL = "/auth/login"


def get_headers_for(client, email, full_name="Test User"):
    user_data = {
        "full_name": full_name,
        "email": email,
        "password": "test12345",
        "timezone": "Asia/Karachi",
    }
    client.post(REGISTER_URL, json=user_data)
    response = client.post(LOGIN_URL, json={"email": email, "password": "test12345"})
    return {"Authorization": "Bearer " + response.json()["data"]["access_token"]}


def get_patient_headers(client):
    return get_headers_for(client, "test@example.com", "Test User")


def get_caregiver_headers(client):
    return get_headers_for(client, "caregiver@example.com", "Care Giver")


def get_third_headers(client):
    return get_headers_for(client, "third@example.com", "Third Person")


def create_code(client, headers, body=None):
    if body is None:
        body = {}
    return client.post(CODE_URL, json=body, headers=headers)


def join(client, headers, code):
    return client.post(JOIN_URL, json={"code": code}, headers=headers)


def insert_expired_code(patient_id, code):
    db_generator = app.dependency_overrides[get_db]()
    db = next(db_generator)
    row = CaregiverInviteCode(
        patient_id=patient_id,
        code=code,
        expires_at=datetime.now(timezone.utc) - timedelta(days=1),
    )
    db.add(row)
    db.commit()
    db_generator.close()


def test_create_code_and_join(client):
    patient_headers = get_patient_headers(client)
    caregiver_headers = get_caregiver_headers(client)

    created = create_code(client, patient_headers)
    code = created.json()["data"]["code"]

    assert created.status_code == 201
    assert len(code) == 6
    assert code.isdigit()

    response = join(client, caregiver_headers, code)
    data = response.json()["data"]

    assert response.status_code == 200
    assert response.json()["message"] == "You are now a caregiver"
    assert data["status"] == "accepted"
    assert data["patient_name"] == "Test User"

    caregivers = client.get(CAREGIVERS_URL, headers=patient_headers).json()["data"]
    assert caregivers[0]["status"] == "accepted"
    assert caregivers[0]["email"] == "caregiver@example.com"


def test_a_code_works_only_once(client):
    patient_headers = get_patient_headers(client)
    caregiver_headers = get_caregiver_headers(client)
    third_headers = get_third_headers(client)

    code = create_code(client, patient_headers).json()["data"]["code"]
    join(client, caregiver_headers, code)
    response = join(client, third_headers, code)

    assert response.status_code == 404
    assert response.json()["message"] == "Invalid or expired code"


def test_wrong_code_fails(client):
    caregiver_headers = get_caregiver_headers(client)
    response = join(client, caregiver_headers, "000000")

    assert response.status_code == 404
    assert response.json()["message"] == "Invalid or expired code"


def test_expired_code_fails(client):
    patient_headers = get_patient_headers(client)
    caregiver_headers = get_caregiver_headers(client)
    patient_id = client.get("/users/me", headers=patient_headers).json()["data"]["id"]
    insert_expired_code(patient_id, "123456")

    response = join(client, caregiver_headers, "123456")

    assert response.status_code == 404
    assert response.json()["message"] == "Invalid or expired code"


def test_own_code_cannot_be_used(client):
    patient_headers = get_patient_headers(client)
    code = create_code(client, patient_headers).json()["data"]["code"]

    response = join(client, patient_headers, code)

    assert response.status_code == 400
    assert response.json()["message"] == "You cannot use your own code"


def test_permissions_of_the_code_are_used(client):
    patient_headers = get_patient_headers(client)
    caregiver_headers = get_caregiver_headers(client)
    body = {
        "can_view_medications": True,
        "can_view_health": True,
        "receive_missed_alerts": False,
    }
    code = create_code(client, patient_headers, body).json()["data"]["code"]
    join(client, caregiver_headers, code)

    patients = client.get(PATIENTS_URL, headers=caregiver_headers).json()["data"]

    assert patients[0]["can_view_health"] is True
    assert patients[0]["receive_missed_alerts"] is False


def test_already_a_caregiver_fails(client):
    patient_headers = get_patient_headers(client)
    caregiver_headers = get_caregiver_headers(client)
    first_code = create_code(client, patient_headers).json()["data"]["code"]
    join(client, caregiver_headers, first_code)

    second_code = create_code(client, patient_headers).json()["data"]["code"]
    response = join(client, caregiver_headers, second_code)

    assert response.status_code == 409
    assert response.json()["message"] == "You are already a caregiver of this person"


def test_many_wrong_codes_lock_the_joining(client):
    caregiver_headers = get_caregiver_headers(client)

    for number in range(10):
        assert join(client, caregiver_headers, "000000").status_code == 404

    response = join(client, caregiver_headers, "000000")

    assert response.status_code == 429
    assert response.json()["message"] == "Too many wrong codes. Please try again in 15 minutes."


def test_at_most_three_active_codes(client):
    patient_headers = get_patient_headers(client)

    for number in range(3):
        assert create_code(client, patient_headers).status_code == 201

    response = create_code(client, patient_headers)

    assert response.status_code == 400
    assert response.json()["message"] == (
        "You already have 3 active codes. Wait until they expire or are used."
    )


def test_patients_list_has_a_today_summary(client):
    patient_headers = get_patient_headers(client)
    caregiver_headers = get_caregiver_headers(client)
    code = create_code(client, patient_headers).json()["data"]["code"]
    join(client, caregiver_headers, code)

    body = {
        "name": "Summary Med",
        "dosage": "100 mg",
        "medication_type": "pill",
        "schedule": {
            "schedule_type": "daily",
            "times": [{"time_of_day": "23:59", "dose_amount": 1}],
        },
    }
    client.post("/medications/with-schedule", json=body, headers=patient_headers)
    # Opening Today creates the dose
    client.get("/doses/today", headers=patient_headers)

    patients = client.get(PATIENTS_URL, headers=caregiver_headers).json()["data"]

    assert patients[0]["today"]["total"] == 1
    assert patients[0]["today"]["pending"] == 1
    assert patients[0]["today"]["taken"] == 0