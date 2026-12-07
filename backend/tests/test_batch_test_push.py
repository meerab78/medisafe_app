REGISTER_URL = "/auth/register"
LOGIN_URL = "/auth/login"
TEST_PUSH_URL = "/devices/test-push"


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


def test_test_push_without_a_device(client):
    headers = get_auth_headers(client)
    response = client.post(TEST_PUSH_URL, headers=headers)
    data = response.json()["data"]

    assert response.status_code == 200
    assert response.json()["message"] == "No device registered. Open the app on a phone first."
    assert data["devices"] == 0
    assert data["sent"] == 0


def test_test_push_with_a_device_counts_it(client):
    headers = get_auth_headers(client)
    body = {"fcm_token": "test-token-aaaaaaaa", "platform": "android"}
    client.post("/devices", json=body, headers=headers)

    response = client.post(TEST_PUSH_URL, headers=headers)
    data = response.json()["data"]

    assert response.status_code == 200
    assert data["devices"] == 1
    # Tests never send real pushes
    assert data["sent"] == 0