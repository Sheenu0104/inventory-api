# Inventory & Order Management API

A backend for tracking product inventory and processing customer orders,
built with **FastAPI** and **PostgreSQL** (SQLite for local dev). Models
the real operational problems an e-commerce backend actually has to
solve: preventing overselling under concurrent load, and enforcing a
correct order lifecycle.

## Why this project

I've built and maintained live Shopify e-commerce stores, so this project
translates something I understand operationally — stock, orders, and what
goes wrong when two people try to buy the same last unit at once — into a
backend I designed and built myself from scratch in Python, rather than a
generic tutorial CRUD app.

## What it actually demonstrates

- **A real concurrency bug, fixed and tested.** Two customers ordering the
  last unit of a product at the same instant is a classic race condition.
  This API prevents it with row-level locking (`SELECT ... FOR UPDATE`),
  and there's an actual multithreaded test proving it — not just a claim
  in the README. See [`tests/test_orders.py`](tests/test_orders.py),
  `test_concurrent_orders_cannot_oversell_last_unit`.
- **A real order state machine**, not a free-text status field. Orders
  move `pending → paid → fulfilled`, or `pending/paid → cancelled`, and
  every other transition (e.g. skipping straight to `fulfilled`,
  reopening a `cancelled` order) is explicitly rejected. The allowed
  transitions live in one place (`app/models/order.py`,
  `ALLOWED_TRANSITIONS`), not scattered across route logic.
- **JWT authentication with role-based access** — `admin` vs `staff`.
  Only admins can create products or adjust stock; any authenticated user
  can place and view orders.
- **A webhook endpoint** simulating a payment provider (Stripe/Razorpay-
  style) callback that confirms payment and drives the order forward,
  authenticated by a shared secret rather than a user token — because a
  webhook call comes from an external system, not a logged-in user.
- **16 passing tests** covering auth, role enforcement, stock rules, the
  full order state machine, and the concurrency case.

## Tech stack

- **FastAPI** — the web framework and request validation layer
- **SQLAlchemy** — ORM and the row-locking mechanism (`with_for_update`)
- **PostgreSQL** in production / **SQLite** for zero-setup local dev (same
  code, switched via one environment variable)
- **python-jose** — JWT creation/verification
- **passlib + bcrypt** — password hashing
- **pytest + httpx** — the test suite, including the threaded concurrency
  test

## Project structure

```
app/
├── main.py                 # FastAPI app, router registration
├── core/
│   ├── config.py            # settings, read from environment
│   ├── database.py          # SQLAlchemy engine/session setup
│   ├── security.py          # password hashing, JWT create/verify
│   └── deps.py               # get_current_user, require_admin
├── models/                  # SQLAlchemy ORM models
│   ├── user.py
│   ├── product.py
│   └── order.py              # includes the state machine transition map
├── schemas/                 # Pydantic request/response models
│   ├── auth.py
│   ├── product.py
│   └── order.py
└── routers/
    ├── auth.py                # signup, login
    ├── products.py            # CRUD + stock adjustment (admin-gated)
    ├── orders.py               # place order, list, status transitions
    └── webhooks.py              # payment confirmation webhook
tests/
├── conftest.py               # isolated test database, fixtures
├── test_auth.py
├── test_products.py
└── test_orders.py            # includes the concurrency test
```

## The concurrency mechanism, explained

The core problem: if two requests both read "1 unit available" before
either one writes a change back, both can succeed — selling one unit
twice. In `app/routers/orders.py`, `place_order` reads each product with:

```python
product = (
    db.query(Product)
    .filter(Product.id == item.product_id)
    .with_for_update()
    .first()
)
```

`.with_for_update()` takes a row-level lock on that product for the
duration of the transaction. If a second request tries to read the same
product while the first transaction is still open, it physically waits at
the database level until the first one commits or rolls back — so it
always sees the true, up-to-date `reserved_quantity`, never a stale value
from before the first order was placed. This is the standard relational-
database mechanism for this class of bug, and it's the kind of thing that
looks fine in single-request manual testing and only breaks under real
concurrent load — which is exactly why there's an automated test for it
rather than relying on manual checking.

**Available stock is always `stock_quantity - reserved_quantity`**, never
`stock_quantity` alone. An order reserves stock (moves it into
`reserved_quantity`) without touching `stock_quantity` — the physical
count only changes when an order is actually fulfilled (shipped) or a
reservation is released (cancelled).

## Setup and run

### 1. Install
```bash
python3 -m venv venv
source venv/bin/activate    # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Configure
```bash
cp .env.example .env
```
The default `.env.example` already points at SQLite (`sqlite:///./inventory.db`)
— no database server needed to run this locally. To use PostgreSQL
instead, change `DATABASE_URL` to something like:
```
DATABASE_URL=postgresql://user:password@localhost:5432/inventory_db
```

### 3. Run
```bash
uvicorn app.main:app --reload
```
Visit **http://localhost:8000/docs** for the interactive Swagger UI —
every endpoint can be tried directly from the browser, including
authenticating with the "Authorize" button.

### 4. Run the tests
```bash
pytest tests/ -v
```
All 16 should pass, including the concurrency test.

## Quick manual walkthrough (via /docs)

1. `POST /auth/signup` with `role: "admin"` to create an admin account
2. `POST /auth/login` (use the "Authorize" button in `/docs` — it handles
   this automatically) to get a token
3. `POST /products` to create a product with some stock
4. `POST /orders` to place an order — check the product afterward and
   notice `reserved_quantity` went up but `stock_quantity` didn't
5. `PATCH /orders/{id}/status` to move it `pending → paid → fulfilled` —
   check the product again; `stock_quantity` only drops now
6. Try `PATCH /orders/{id}/status` straight from `pending` to `fulfilled`
   on a fresh order — it's correctly rejected

## What I'd add with more time

- Pagination metadata (total count, next/prev) on the list endpoints,
  not just `skip`/`limit`
- Alembic migrations wired up for actual schema versioning (the
  dependency is already included) instead of `create_all` on startup
- A background job (tying into the async task-queue portfolio project)
  to auto-cancel `pending` orders that never get paid within some window
- Structured logging and request IDs for real observability
