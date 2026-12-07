from app.core.cors import get_cors_origins

WIZARD_URL = "/options/appointment-wizard"


def test_every_response_has_a_request_id(client):
    response = client.get(WIZARD_URL)

    assert response.status_code == 200
    assert len(response.headers["x-request-id"]) == 12


def test_request_id_from_the_app_is_kept(client):
    response = client.get(WIZARD_URL, headers={"X-Request-ID": "app-abc-123"})

    assert response.headers["x-request-id"] == "app-abc-123"


def test_cors_origins_are_read_from_text():
    text = " https://a.com, ,http://b.com "

    assert get_cors_origins(text) == ["https://a.com", "http://b.com"]
    assert get_cors_origins("") == []
    assert get_cors_origins(None) == []