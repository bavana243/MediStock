import re
from datetime import date, timedelta

import pytest
from werkzeug.security import generate_password_hash

from app import create_app
from models.database import Batch, Medicine, Sale, SaleRequest, StockMovement, User, db


@pytest.fixture
def app():
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "WTF_CSRF_ENABLED": False,
    })
    with app.app_context():
        db.session.add(User(
            username="test-admin",
            full_name="Test Administrator",
            password_hash=generate_password_hash("test-password"),
        ))
        db.session.commit()
    yield app
    with app.app_context():
        db.session.remove()


@pytest.fixture
def client(app):
    return app.test_client()


def create_batch_for_edit(app, batch_number="EDIT-001", quantity_received=10, available_quantity=None):
    with app.app_context():
        medicine = Medicine(
            name=f"Medicine for {batch_number}",
            category="Test",
            manufacturer="Test Labs",
            unit="tablets",
            purchase_price=10,
            selling_price=15,
            reorder_level=5,
        )
        db.session.add(medicine)
        db.session.flush()
        batch = Batch(
            medicine_id=medicine.id,
            batch_number=batch_number,
            manufacturing_date=date(2024, 1, 1),
            expiry_date=date(2027, 1, 1),
            quantity_received=quantity_received,
            available_quantity=(
                quantity_received if available_quantity is None else available_quantity
            ),
            purchase_price=10,
        )
        db.session.add(batch)
        db.session.commit()
        return batch.id


def authenticate_batch_client(client):
    with client.session_transaction() as session:
        session["user_id"] = 1
        session["full_name"] = "Test Administrator"
        session["csrf_token"] = "batch-edit-csrf"
    return "batch-edit-csrf"


def test_medicine_creation(client, app):
    with app.app_context():
        medicine = Medicine(
            name="Test Medicine",
            category="Test",
            manufacturer="Test Labs",
            unit="tablets",
            purchase_price=10,
            selling_price=15,
            reorder_level=5,
        )
        db.session.add(medicine)
        db.session.commit()
        assert Medicine.query.filter_by(name="Test Medicine").first() is not None


@pytest.mark.parametrize(
    "price",
    ["NaN", "Infinity", "-0.01", "1.234", "100000000.00"],
)
def test_medicine_creation_rejects_invalid_prices(client, app, price):
    csrf_token = authenticate_batch_client(client)
    response = client.post("/medicines/add", data={
        "csrf_token": csrf_token,
        "name": "Invalid Price Medicine",
        "category": "Test",
        "manufacturer": "Test Labs",
        "unit": "tablets",
        "purchase_price": price,
        "selling_price": "15.00",
        "reorder_level": "5",
    })

    assert response.status_code == 200
    assert b"Please enter valid medicine details." in response.data
    with app.app_context():
        assert Medicine.query.count() == 0


def test_medicine_edit_rejects_invalid_price_without_changes(client, app):
    with app.app_context():
        medicine = Medicine(
            name="Editable Medicine",
            category="Test",
            manufacturer="Test Labs",
            unit="tablets",
            purchase_price=10,
            selling_price=15,
            reorder_level=5,
        )
        db.session.add(medicine)
        db.session.commit()
        medicine_id = medicine.id

    csrf_token = authenticate_batch_client(client)
    response = client.post(f"/medicines/{medicine_id}/edit", data={
        "csrf_token": csrf_token,
        "name": "Changed Medicine",
        "category": "Test",
        "manufacturer": "Test Labs",
        "unit": "tablets",
        "purchase_price": "NaN",
        "selling_price": "15.00",
        "reorder_level": "5",
    })

    assert response.status_code == 200
    assert b"Please enter valid medicine details." in response.data
    with app.app_context():
        medicine = db.session.get(Medicine, medicine_id)
        assert medicine.name == "Editable Medicine"
        assert medicine.purchase_price == 10


@pytest.mark.parametrize(
    ("role", "is_active"),
    [("staff", True), ("administrator", False)],
)
def test_non_administrator_or_inactive_user_cannot_access_inventory(
    client, app, role, is_active
):
    with app.app_context():
        staff_user = User(
            username=f"test-{role}-{is_active}",
            full_name="Test User",
            role=role,
            is_active=is_active,
            password_hash=generate_password_hash("test-password"),
        )
        db.session.add(staff_user)
        db.session.commit()
        staff_user_id = staff_user.id

    with client.session_transaction() as session:
        session["user_id"] = staff_user_id
        session["csrf_token"] = "staff-csrf-token"

    response = client.get("/medicines")

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")
    with client.session_transaction() as session:
        assert "user_id" not in session

    login_page = client.get("/login")
    with client.session_transaction() as session:
        login_csrf = session["csrf_token"]
    login_response = client.post("/login", data={
        "username": f"test-{role}-{is_active}",
        "password": "test-password",
        "csrf_token": login_csrf,
    })
    assert login_page.status_code == 200
    assert login_response.status_code == 200
    assert b"Invalid username or password." in login_response.data


def test_duplicate_sale_token_only_records_once(client, app):
    with app.app_context():
        user = User(
            username="sales-admin",
            full_name="Sales Admin",
            password_hash=generate_password_hash("test-password"),
        )
        medicine = Medicine(
            name="Sale Medicine",
            category="Test",
            manufacturer="Test Labs",
            unit="tablets",
            purchase_price=10,
            selling_price=15,
            reorder_level=5,
        )
        db.session.add_all([user, medicine])
        db.session.flush()
        db.session.add(Batch(
            medicine_id=medicine.id,
            batch_number="SALE-001",
            manufacturing_date=date.today(),
            expiry_date=date.today() + timedelta(days=180),
            quantity_received=10,
            available_quantity=10,
            purchase_price=10,
        ))
        db.session.commit()

    login_page = client.get("/login")
    with client.session_transaction() as session:
        login_csrf = session["csrf_token"]
    client.post("/login", data={
        "username": "sales-admin",
        "password": "test-password",
        "csrf_token": login_csrf,
    })

    sales_page = client.get("/sales")
    request_token = re.search(
        r'name="request_token" value="([^"]+)"', sales_page.get_data(as_text=True)
    ).group(1)
    with client.session_transaction() as session:
        sale_csrf = session["csrf_token"]

    sale_data = {
        "medicine_id": "1",
        "quantity": "3",
        "sale_date": date.today().isoformat(),
        "request_token": request_token,
        "csrf_token": sale_csrf,
    }
    assert client.post("/sales", data=sale_data).status_code == 302
    duplicate_response = client.post("/sales", data=sale_data)
    assert duplicate_response.status_code == 200
    assert b"already been submitted" in duplicate_response.data

    with app.app_context():
        assert Sale.query.count() == 1
        assert StockMovement.query.filter_by(movement_type="OUT").count() == 1
        assert Batch.query.filter_by(batch_number="SALE-001").one().available_quantity == 7
        sale = Sale.query.one()
        sale_request = SaleRequest.query.one()
        expected_user_id = User.query.filter_by(username="sales-admin").one().id
        assert sale_request.user_id == expected_user_id
        assert sale.user_id == expected_user_id
        assert sale.sale_request_id == sale_request.id


def test_crafted_batch_id_cannot_bypass_fefo(client, app):
    with app.app_context():
        user = User(
            username="fefo-admin",
            full_name="FEFO Admin",
            password_hash=generate_password_hash("test-password"),
        )
        medicine = Medicine(
            name="FEFO Medicine",
            category="Test",
            manufacturer="Test Labs",
            unit="tablets",
            purchase_price=10,
            selling_price=15,
            reorder_level=5,
        )
        db.session.add_all([user, medicine])
        db.session.flush()
        db.session.add_all([
            Batch(
                medicine_id=medicine.id,
                batch_number="FEFO-EARLY",
                manufacturing_date=date.today(),
                expiry_date=date.today() + timedelta(days=30),
                quantity_received=4,
                available_quantity=4,
                purchase_price=10,
            ),
            Batch(
                medicine_id=medicine.id,
                batch_number="FEFO-LATE",
                manufacturing_date=date.today(),
                expiry_date=date.today() + timedelta(days=60),
                quantity_received=4,
                available_quantity=4,
                purchase_price=10,
            ),
        ])
        db.session.commit()
        medicine_id = medicine.id
        late_batch_id = Batch.query.filter_by(batch_number="FEFO-LATE").one().id

    c = client
    c.get("/login")
    with c.session_transaction() as session:
        login_csrf = session["csrf_token"]
    c.post("/login", data={
        "username": "fefo-admin",
        "password": "test-password",
        "csrf_token": login_csrf,
    })
    page = c.get("/sales")
    token = re.search(
        r'name="request_token" value="([^"]+)"', page.get_data(as_text=True)
    ).group(1)
    with c.session_transaction() as session:
        sale_csrf = session["csrf_token"]

    response = c.post("/sales", data={
        "medicine_id": str(medicine_id),
        "batch_id": str(late_batch_id),
        "quantity": "6",
        "sale_date": date.today().isoformat(),
        "request_token": token,
        "csrf_token": sale_csrf,
    })
    assert response.status_code == 302

    with app.app_context():
        allocations = {
            sale.batch.batch_number: sale.quantity
            for sale in Sale.query.all()
        }
        assert allocations == {"FEFO-EARLY": 4, "FEFO-LATE": 2}
        assert Batch.query.filter_by(batch_number="FEFO-EARLY").one().available_quantity == 0
        assert Batch.query.filter_by(batch_number="FEFO-LATE").one().available_quantity == 2


def test_failed_sale_rolls_back_stock_sales_and_movements(client, app):
    with app.app_context():
        user = User(
            username="rollback-admin",
            full_name="Rollback Admin",
            password_hash=generate_password_hash("test-password"),
        )
        medicine = Medicine(
            name="Rollback Medicine",
            category="Test",
            manufacturer="Test Labs",
            unit="tablets",
            purchase_price=10,
            selling_price=15,
            reorder_level=5,
        )
        db.session.add_all([user, medicine])
        db.session.flush()
        db.session.add(Batch(
            medicine_id=medicine.id,
            batch_number="ROLLBACK-001",
            manufacturing_date=date.today(),
            expiry_date=date.today() + timedelta(days=180),
            quantity_received=5,
            available_quantity=5,
            purchase_price=10,
        ))
        db.session.commit()
        medicine_id = medicine.id

    c = client
    c.get("/login")
    with c.session_transaction() as session:
        login_csrf = session["csrf_token"]
    c.post("/login", data={
        "username": "rollback-admin",
        "password": "test-password",
        "csrf_token": login_csrf,
    })
    page = c.get("/sales")
    token = re.search(
        r'name="request_token" value="([^"]+)"', page.get_data(as_text=True)
    ).group(1)
    with c.session_transaction() as session:
        sale_csrf = session["csrf_token"]

    response = c.post("/sales", data={
        "medicine_id": str(medicine_id),
        "quantity": "6",
        "sale_date": date.today().isoformat(),
        "request_token": token,
        "csrf_token": sale_csrf,
    })
    assert response.status_code == 200
    assert b"Insufficient available stock" in response.data

    with app.app_context():
        assert Sale.query.count() == 0
        assert SaleRequest.query.count() == 0
        assert StockMovement.query.count() == 0
        assert Batch.query.filter_by(batch_number="ROLLBACK-001").one().available_quantity == 5


def test_batch_edit_preserves_stock_and_history(client, app):
    batch_id = create_batch_for_edit(
        app,
        batch_number="EDIT-001",
        quantity_received=10,
        available_quantity=8,
    )
    with app.app_context():
        batch = db.session.get(Batch, batch_id)
        medicine_id = batch.medicine_id
        db.session.add(
            Sale(
                medicine_id=medicine_id,
                batch_id=batch_id,
                quantity=2,
                unit_price=3,
                total_amount=6,
                sale_date=date(2026, 1, 1),
            )
        )
        db.session.add_all([
            StockMovement(
                medicine_id=medicine_id,
                batch_id=batch_id,
                movement_type="IN",
                quantity=10,
                reference="EDIT-001",
                notes="Batch received",
            ),
            StockMovement(
                medicine_id=medicine_id,
                batch_id=batch_id,
                movement_type="OUT",
                quantity=2,
                reference="SALE-2026-01-01",
                notes="FEFO sale allocation",
            ),
        ])
        db.session.commit()
        sale_before = (
            Sale.query.one().id,
            Sale.query.one().batch_id,
            Sale.query.one().quantity,
            Sale.query.one().unit_price,
            Sale.query.one().total_amount,
        )
        movements_before = [
            (movement.id, movement.batch_id, movement.movement_type,
             movement.quantity, movement.reference, movement.notes)
            for movement in StockMovement.query.order_by(StockMovement.id).all()
        ]

    csrf_token = authenticate_batch_client(client)
    edit_url = f"/batches/{batch_id}/edit"
    edit_page = client.get(edit_url)
    assert edit_page.status_code == 200
    assert b'name="quantity_received"' not in edit_page.data
    assert b'name="available_quantity"' not in edit_page.data

    batches_page = client.get("/batches")
    assert f'href="{edit_url}"'.encode() in batches_page.data

    response = client.post(edit_url, data={
        "csrf_token": csrf_token,
        "batch_number": "EDIT-UPDATED",
        "manufacturing_date": "2024-02-01",
        "expiry_date": "2028-02-01",
        "purchase_price": "12.75",
        "quantity_received": "999",
        "available_quantity": "999",
    })
    assert response.status_code == 302

    with app.app_context():
        batch = db.session.get(Batch, batch_id)
        assert batch.batch_number == "EDIT-UPDATED"
        assert batch.manufacturing_date == date(2024, 2, 1)
        assert batch.expiry_date == date(2028, 2, 1)
        assert batch.purchase_price == 12.75
        assert batch.quantity_received == 10
        assert batch.available_quantity == 8
        sale = Sale.query.one()
        assert (
            sale.id,
            sale.batch_id,
            sale.quantity,
            sale.unit_price,
            sale.total_amount,
        ) == sale_before
        movements_after = [
            (movement.id, movement.batch_id, movement.movement_type,
             movement.quantity, movement.reference, movement.notes)
            for movement in StockMovement.query.order_by(StockMovement.id).all()
        ]
        assert movements_after == movements_before


def test_batch_edit_rejects_duplicate_batch_number(client, app):
    batch_id = create_batch_for_edit(app, batch_number="EDIT-001")
    create_batch_for_edit(app, batch_number="EDIT-002")
    csrf_token = authenticate_batch_client(client)

    response = client.post(f"/batches/{batch_id}/edit", data={
        "csrf_token": csrf_token,
        "batch_number": "EDIT-002",
        "manufacturing_date": "2024-02-01",
        "expiry_date": "2028-02-01",
        "purchase_price": "12.75",
    })

    assert response.status_code == 200
    assert b"A batch with this number already exists." in response.data
    with app.app_context():
        assert db.session.get(Batch, batch_id).batch_number == "EDIT-001"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("batch_number", ""),
        ("batch_number", "B" * 81),
        ("manufacturing_date", "not-a-date"),
        ("manufacturing_date", "2028-02-01"),
        ("expiry_date", "2023-12-31"),
        ("purchase_price", ""),
        ("purchase_price", "not-a-price"),
        ("purchase_price", "-0.01"),
        ("purchase_price", "1.234"),
        ("purchase_price", "NaN"),
        ("purchase_price", "100000000.00"),
    ],
)
def test_invalid_batch_edit_is_rejected(client, app, field, value):
    batch_id = create_batch_for_edit(app)
    csrf_token = authenticate_batch_client(client)
    data = {
        "csrf_token": csrf_token,
        "batch_number": "EDIT-CHANGED",
        "manufacturing_date": "2024-02-01",
        "expiry_date": "2028-02-01",
        "purchase_price": "12.75",
    }
    data[field] = value

    response = client.post(f"/batches/{batch_id}/edit", data=data)

    assert response.status_code == 200
    assert b"Please enter valid batch details." in response.data or (
        b"Please enter a valid purchase price." in response.data
    )
    with app.app_context():
        batch = db.session.get(Batch, batch_id)
        assert batch.batch_number == "EDIT-001"
        assert batch.manufacturing_date == date(2024, 1, 1)
        assert batch.expiry_date == date(2027, 1, 1)
        assert batch.purchase_price == 10


def test_batch_delete_succeeds_without_history(client, app):
    batch_id = create_batch_for_edit(app)
    csrf_token = authenticate_batch_client(client)

    batches_page = client.get("/batches")
    assert b"onsubmit=\"return confirm('Delete this batch?');\"" in batches_page.data

    response = client.post(
        f"/batches/{batch_id}/delete",
        data={"csrf_token": csrf_token},
    )

    assert response.status_code == 302
    with app.app_context():
        assert db.session.get(Batch, batch_id) is None


def test_batch_delete_is_blocked_by_sales_history(client, app):
    batch_id = create_batch_for_edit(app)
    with app.app_context():
        batch = db.session.get(Batch, batch_id)
        db.session.add(
            Sale(
                medicine_id=batch.medicine_id,
                batch_id=batch.id,
                quantity=1,
                unit_price=3,
                total_amount=3,
                sale_date=date(2026, 1, 1),
            )
        )
        db.session.commit()
        sale_id = Sale.query.one().id

    csrf_token = authenticate_batch_client(client)
    response = client.post(
        f"/batches/{batch_id}/delete",
        data={"csrf_token": csrf_token},
    )

    assert response.status_code == 302
    with client.session_transaction() as session:
        assert session["_flashes"][-1][1] == (
            "Cannot delete this batch because it has sales history."
        )
    with app.app_context():
        assert db.session.get(Batch, batch_id) is not None
        assert db.session.get(Sale, sale_id) is not None


def test_batch_delete_is_blocked_by_stock_movement_history(client, app):
    batch_id = create_batch_for_edit(app)
    with app.app_context():
        batch = db.session.get(Batch, batch_id)
        movement = StockMovement(
            medicine_id=batch.medicine_id,
            batch_id=batch.id,
            movement_type="IN",
            quantity=10,
            reference=batch.batch_number,
            notes="Batch received",
        )
        db.session.add(movement)
        db.session.commit()
        movement_id = movement.id

    csrf_token = authenticate_batch_client(client)
    response = client.post(
        f"/batches/{batch_id}/delete",
        data={"csrf_token": csrf_token},
    )

    assert response.status_code == 302
    with client.session_transaction() as session:
        assert session["_flashes"][-1][1] == (
            "Cannot delete this batch because it has stock movement history."
        )
    with app.app_context():
        assert db.session.get(Batch, batch_id) is not None
        assert db.session.get(StockMovement, movement_id) is not None


@pytest.mark.parametrize("batch_id", ["999999", "not-a-number"])
def test_batch_delete_returns_not_found_for_invalid_ids(client, app, batch_id):
    csrf_token = authenticate_batch_client(client)

    response = client.post(
        f"/batches/{batch_id}/delete",
        data={"csrf_token": csrf_token},
    )

    assert response.status_code == 404
    with app.app_context():
        assert Batch.query.count() == 0
