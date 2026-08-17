def test_signup_and_login(client):
    signup_resp = client.post(
        "/auth/signup",
        json={"email": "user1@example.com", "password": "securepass123"},
    )
    assert signup_resp.status_code == 201
    assert signup_resp.json()["email"] == "user1@example.com"
    assert signup_resp.json()["role"] == "staff"  # default role

    login_resp = client.post(
        "/auth/login",
        data={"username": "user1@example.com", "password": "securepass123"},
    )
    assert login_resp.status_code == 200
    assert "access_token" in login_resp.json()


def test_signup_duplicate_email_rejected(client):
    client.post("/auth/signup", json={"email": "dup@example.com", "password": "pass12345"})
    second = client.post("/auth/signup", json={"email": "dup@example.com", "password": "pass12345"})
    assert second.status_code == 400


def test_login_wrong_password_rejected(client):
    client.post("/auth/signup", json={"email": "user2@example.com", "password": "correctpass1"})
    resp = client.post(
        "/auth/login",
        data={"username": "user2@example.com", "password": "wrongpassword"},
    )
    assert resp.status_code == 401


def test_protected_route_requires_token(client):
    resp = client.get("/products")
    assert resp.status_code == 401
