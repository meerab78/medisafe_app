from datetime import timedelta

from app.utils.timezone_util import get_today_for_timezone

REGISTER_URL = "/auth/register"
LOGIN_URL = "/auth/login"
SETTINGS_URL = "/settings"
PROFILE_URL = "/users/me"
APPOINTMENTS_URL = "/appointments"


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


def make_settings_body(language=None, show_names=None):
    body = {
        "reminders_enabled": True,
        "snooze_minutes": 10,
        "refill_alerts_enabled": True,
    }
    if language is not None:
        body["language"] = language
    if show_names is not None:
        body["show_names_on_lock_screen"] = show_names
    return body


# ---------------- Settings ----------------


def test_settings_have_language_and_lock_screen_defaults(client):
    headers = get_auth_headers(client)
    data = client.get(SETTINGS_URL, headers=headers).json()["data"]

    assert data["language"] == "en"
    assert data["show_names_on_lock_screen"] is True
    values = []
    for option in data["language_options"]:
        values.append(option["value"])
    assert values == ["en", "ur", "roman_ur"]


def test_update_language_and_lock_screen_switch(client):
    headers = get_auth_headers(client)
    body = make_settings_body(language="roman_ur", show_names=False)
    response = client.put(SETTINGS_URL, json=body, headers=headers)
    data = response.json()["data"]

    assert response.status_code == 200
    assert data["language"] == "roman_ur"
    assert data["show_names_on_lock_screen"] is False


def test_old_three_field_body_keeps_the_new_settings(client):
    headers = get_auth_headers(client)
    client.put(SETTINGS_URL, json=make_settings_body(language="ur"), headers=headers)

    response = client.put(SETTINGS_URL, json=make_settings_body(), headers=headers)

    assert response.status_code == 200
    assert response.json()["data"]["language"] == "ur"


def test_invalid_language_fails(client):
    headers = get_auth_headers(client)
    response = client.put(
        SETTINGS_URL, json=make_settings_body(language="fr"), headers=headers
    )

    assert response.status_code == 422
    assert response.json()["errors"][0]["field"] == "language"


# ---------------- Partial profile update ----------------


def test_update_only_the_name(client):
    headers = get_auth_headers(client)
    response = client.put(PROFILE_URL, json={"full_name": "New Name"}, headers=headers)
    data = response.json()["data"]

    assert response.status_code == 200
    assert data["full_name"] == "New Name"
    assert data["timezone"] == "Asia/Karachi"


def test_update_only_the_timezone(client):
    headers = get_auth_headers(client)
    response = client.put(PROFILE_URL, json={"timezone": "Europe/London"}, headers=headers)
    data = response.json()["data"]

    assert response.status_code == 200
    assert data["timezone"] == "Europe/London"
    assert data["full_name"] == "Test User"


def test_empty_profile_update_changes_nothing(client):
    headers = get_auth_headers(client)
    response = client.put(PROFILE_URL, json={}, headers=headers)
    data = response.json()["data"]

    assert response.status_code == 200
    assert data["full_name"] == "Test User"
    assert data["timezone"] == "Asia/Karachi"


def test_invalid_timezone_in_a_partial_update_fails(client):
    headers = get_auth_headers(client)
    response = client.put(PROFILE_URL, json={"timezone": "abc"}, headers=headers)

    assert response.status_code == 422
    assert response.json()["errors"][0]["field"] == "timezone"


# ---------------- Appointment date range ----------------


def day_text(days_from_today):
    day = get_today_for_timezone("Asia/Karachi") + timedelta(days=days_from_today)
    return day.isoformat()


def add_appointment(client, headers, title, days_from_today):
    body = {
        "title": title,
        "appointment_at": day_text(days_from_today) + "T16:30:00",
    }
    client.post(APPOINTMENTS_URL, json=body, headers=headers)


def get_titles(response):
    titles = []
    for item in response.json()["data"]:
        titles.append(item["title"])
    return titles


def test_appointments_between_two_dates(client):
    headers = get_auth_headers(client)
    add_appointment(client, headers, "A", 10)
    add_appointment(client, headers, "B", 20)
    add_appointment(client, headers, "C", 30)

    params = {"from": day_text(5), "to": day_text(15)}
    response = client.get(APPOINTMENTS_URL, params=params, headers=headers)

    assert response.status_code == 200
    assert get_titles(response) == ["A"]


def test_appointments_from_a_date_only(client):
    headers = get_auth_headers(client)
    add_appointment(client, headers, "A", 10)
    add_appointment(client, headers, "B", 20)
    add_appointment(client, headers, "C", 30)

    response = client.get(
        APPOINTMENTS_URL, params={"from": day_text(15)}, headers=headers
    )

    assert get_titles(response) == ["B", "C"]


def test_from_after_to_fails(client):
    headers = get_auth_headers(client)
    params = {"from": day_text(15), "to": day_text(5)}
    response = client.get(APPOINTMENTS_URL, params=params, headers=headers)

    assert response.status_code == 400
    assert response.json()["message"] == "From date must not be after to date"