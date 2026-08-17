def auth_header(token):
    return {"Authorization": f"Bearer {token}"}


def test_admin_can_create_product(client, admin_token):
    resp = client.post(
        "/products",
        json={"sku": "SKU-001", "name": "Cotton Tee", "price": "499.00", "stock_quantity": 20},
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["sku"] == "SKU-001"
    assert body["available_quantity"] == 20


def test_staff_cannot_create_product(client, staff_token):
    resp = client.post(
        "/products",
        json={"sku": "SKU-002", "name": "Denim Jacket", "price": "1999.00", "stock_quantity": 5},
        headers=auth_header(staff_token),
    )
    assert resp.status_code == 403


def test_duplicate_sku_rejected(client, admin_token):
    payload = {"sku": "SKU-DUP", "name": "Item", "price": "100.00", "stock_quantity": 1}
    client.post("/products", json=payload, headers=auth_header(admin_token))
    resp = client.post("/products", json=payload, headers=auth_header(admin_token))
    assert resp.status_code == 400


def test_admin_can_adjust_stock(client, admin_token):
    create = client.post(
        "/products",
        json={"sku": "SKU-003", "name": "Cap", "price": "299.00", "stock_quantity": 10},
        headers=auth_header(admin_token),
    )
    product_id = create.json()["id"]

    adjust = client.post(
        f"/products/{product_id}/adjust-stock",
        json={"delta": 15},
        headers=auth_header(admin_token),
    )
    assert adjust.status_code == 200
    assert adjust.json()["stock_quantity"] == 25


def test_cannot_reduce_stock_below_reserved(client, admin_token, staff_token):
    create = client.post(
        "/products",
        json={"sku": "SKU-004", "name": "Hoodie", "price": "1499.00", "stock_quantity": 5},
        headers=auth_header(admin_token),
    )
    product_id = create.json()["id"]

    # Reserve 3 units via an order
    client.post(
        "/orders",
        json={
            "customer_email": "buyer@example.com",
            "items": [{"product_id": product_id, "quantity": 3}],
        },
        headers=auth_header(staff_token),
    )

    # Try to reduce stock to below the 3 reserved units
    resp = client.post(
        f"/products/{product_id}/adjust-stock",
        json={"delta": -4},  # would bring stock to 1, but 3 are reserved
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 400
