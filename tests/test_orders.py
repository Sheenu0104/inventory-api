from concurrent.futures import ThreadPoolExecutor


def auth_header(token):
    return {"Authorization": f"Bearer {token}"}


def create_test_product(client, admin_token, stock=10):
    resp = client.post(
        "/products",
        json={"sku": "ORD-SKU", "name": "Test Widget", "price": "100.00", "stock_quantity": stock},
        headers=auth_header(admin_token),
    )
    return resp.json()["id"]


def test_place_order_reserves_stock(client, admin_token, staff_token):
    product_id = create_test_product(client, admin_token, stock=10)

    resp = client.post(
        "/orders",
        json={
            "customer_email": "buyer@example.com",
            "items": [{"product_id": product_id, "quantity": 4}],
        },
        headers=auth_header(staff_token),
    )
    assert resp.status_code == 201
    assert resp.json()["status"] == "pending"

    product = client.get(f"/products/{product_id}", headers=auth_header(staff_token)).json()
    assert product["stock_quantity"] == 10  # unchanged - nothing shipped yet
    assert product["reserved_quantity"] == 4
    assert product["available_quantity"] == 6


def test_cannot_order_more_than_available(client, admin_token, staff_token):
    product_id = create_test_product(client, admin_token, stock=3)

    resp = client.post(
        "/orders",
        json={
            "customer_email": "buyer@example.com",
            "items": [{"product_id": product_id, "quantity": 5}],
        },
        headers=auth_header(staff_token),
    )
    assert resp.status_code == 409  # conflict: not enough stock


def test_order_state_machine_valid_path(client, admin_token, staff_token):
    product_id = create_test_product(client, admin_token, stock=10)
    order = client.post(
        "/orders",
        json={
            "customer_email": "buyer@example.com",
            "items": [{"product_id": product_id, "quantity": 2}],
        },
        headers=auth_header(staff_token),
    ).json()
    order_id = order["id"]

    # pending -> paid
    resp = client.patch(
        f"/orders/{order_id}/status", json={"status": "paid"}, headers=auth_header(staff_token)
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "paid"

    # paid -> fulfilled
    resp = client.patch(
        f"/orders/{order_id}/status",
        json={"status": "fulfilled"},
        headers=auth_header(staff_token),
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "fulfilled"

    # stock should now actually be decremented (shipped)
    product = client.get(f"/products/{product_id}", headers=auth_header(staff_token)).json()
    assert product["stock_quantity"] == 8
    assert product["reserved_quantity"] == 0


def test_cannot_fulfill_a_pending_order(client, admin_token, staff_token):
    """The state machine should reject skipping straight from pending to
    fulfilled without going through paid first."""
    product_id = create_test_product(client, admin_token, stock=10)
    order = client.post(
        "/orders",
        json={
            "customer_email": "buyer@example.com",
            "items": [{"product_id": product_id, "quantity": 1}],
        },
        headers=auth_header(staff_token),
    ).json()

    resp = client.patch(
        f"/orders/{order['id']}/status",
        json={"status": "fulfilled"},
        headers=auth_header(staff_token),
    )
    assert resp.status_code == 400


def test_cancel_releases_reservation_without_touching_stock(client, admin_token, staff_token):
    product_id = create_test_product(client, admin_token, stock=10)
    order = client.post(
        "/orders",
        json={
            "customer_email": "buyer@example.com",
            "items": [{"product_id": product_id, "quantity": 3}],
        },
        headers=auth_header(staff_token),
    ).json()

    client.patch(
        f"/orders/{order['id']}/status",
        json={"status": "cancelled"},
        headers=auth_header(staff_token),
    )

    product = client.get(f"/products/{product_id}", headers=auth_header(staff_token)).json()
    assert product["stock_quantity"] == 10  # untouched - nothing was shipped
    assert product["reserved_quantity"] == 0  # reservation released
    assert product["available_quantity"] == 10


def test_cannot_reopen_a_cancelled_order(client, admin_token, staff_token):
    product_id = create_test_product(client, admin_token, stock=10)
    order = client.post(
        "/orders",
        json={
            "customer_email": "buyer@example.com",
            "items": [{"product_id": product_id, "quantity": 1}],
        },
        headers=auth_header(staff_token),
    ).json()

    client.patch(
        f"/orders/{order['id']}/status",
        json={"status": "cancelled"},
        headers=auth_header(staff_token),
    )
    resp = client.patch(
        f"/orders/{order['id']}/status", json={"status": "paid"}, headers=auth_header(staff_token)
    )
    assert resp.status_code == 400  # cancelled is a terminal state


def test_concurrent_orders_cannot_oversell_last_unit(client, admin_token, staff_token):
    """
    The key concurrency test. Two requests race to buy the same 1 unit of
    stock at (as close to) the same instant as a test can arrange.

    Without the row-level lock in place_order (`.with_for_update()`), both
    threads could read "1 available" before either commits, and both would
    succeed - overselling a unit that doesn't exist. With the lock in
    place, the second thread is forced to wait for the first transaction
    to finish, then re-reads the now-updated reserved_quantity and
    correctly gets rejected.

    Note: this test runs against SQLite for portability (no separate
    database server needed to run the test suite). SQLite doesn't have
    true row-level locking - it serializes at the whole-database-file
    level - so this test verifies the *correctness invariant* (never more
    than 1 unit sold) rather than proving true row-level concurrency.
    Against PostgreSQL (what a real deployment would use), the same
    `.with_for_update()` code produces genuine row-level locking instead
    of file-level locking, which is the production-realistic version of
    this same protection.
    """
    product_id = create_test_product(client, admin_token, stock=1)

    def attempt_order():
        return client.post(
            "/orders",
            json={
                "customer_email": "racer@example.com",
                "items": [{"product_id": product_id, "quantity": 1}],
            },
            headers=auth_header(staff_token),
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        future_a = executor.submit(attempt_order)
        future_b = executor.submit(attempt_order)
        result_a = future_a.result()
        result_b = future_b.result()

    statuses = sorted([result_a.status_code, result_b.status_code])
    # Exactly one order succeeds (201), the other is correctly rejected
    # for insufficient stock (409) - never both succeeding.
    assert statuses == [201, 409]

    product = client.get(f"/products/{product_id}", headers=auth_header(staff_token)).json()
    assert product["reserved_quantity"] == 1  # only the winning order reserved stock
    assert product["available_quantity"] == 0
