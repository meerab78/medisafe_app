REGISTER_URL = "/auth/register"
LOGIN_URL = "/auth/login"
PROFILE_URL = "/users/me"


def make_user_data(email="test@example.com"):
    user_data = {
        "full_name": "Test User",
        "email": email,
        "password": "test12345",
        "timezone": "Asia/Karachi",
    }
    return user_data


def get_headers_for(client, email):
    client.post(REGISTER_URL, json=make_user_data(email))
    login_data = {"email": email, "password": "test12345"}
    response = client.post(LOGIN_URL, json=login_data)
    token = response.json()["data"]["access_token"]
    return {"Authorization": "Bearer " + token}


def delete_account(client, headers, password):
    # DELETE with a body needs client.request
    return client.request(
        "DELETE", PROFILE_URL, json={"password": password}, headers=headers
    )


def test_delete_account_success(client):
    headers = get_headers_for(client, "test@example.com")

    response = delete_account(client, headers, "test12345")
    body = response.json()

    assert response.status_code == 200
    assert body["success"] is True
    assert body["message"] == "Account deleted successfully"

    # The old token and the old login do not work any more
    profile = client.get(PROFILE_URL, headers=headers)
    assert profile.status_code in (401, 403)

    login_data = {"email": "test@example.com", "password": "test12345"}
    login = client.post(LOGIN_URL, json=login_data)
    assert login.status_code == 401


def test_wrong_password_does_not_delete(client):
    headers = get_headers_for(client, "test@example.com")

    response = delete_account(client, headers, "wrong-password")
    body = response.json()

    assert response.status_code == 400
    assert body["success"] is False
    assert body["message"] == "Password is incorrect"

    # The account still works
    profile = client.get(PROFILE_URL, headers=headers)
    assert profile.status_code == 200


def test_missing_password_fails(client):
    headers = get_headers_for(client, "test@example.com")

    response = client.request("DELETE", PROFILE_URL, json={}, headers=headers)
    body = response.json()

    assert response.status_code == 422
    assert body["message"] == "Invalid input data"
    assert body["errors"][0]["field"] == "password"


def test_delete_account_requires_a_token(client):
    response = client.request("DELETE", PROFILE_URL, json={"password": "test12345"})

    # Depending on the FastAPI version this is 401 or 403
    assert response.status_code in (401, 403)


def test_the_same_email_can_register_again(client):
    headers = get_headers_for(client, "test@example.com")
    delete_account(client, headers, "test12345")

    response = client.post(REGISTER_URL, json=make_user_data("test@example.com"))

    assert response.status_code == 201


def test_other_users_are_not_affected(client):
    first_headers = get_headers_for(client, "test@example.com")
    second_headers = get_headers_for(client, "other@example.com")

    delete_account(client, first_headers, "test12345")

    profile = client.get(PROFILE_URL, headers=second_headers)
    assert profile.status_code == 200
    assert profile.json()["data"]["email"] == "other@example.com"