import re
from datetime import date
from io import BytesIO

import pytest
from sqlalchemy import event
from sqlalchemy.exc import IntegrityError
from werkzeug.security import generate_password_hash

from app import create_app
from models.database import Batch, Medicine, StockMovement, User, db


@pytest.fixture
def app(tmp_path):
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "BULK_IMPORT_STAGING_DIR": str(tmp_path),
    })
    with app.app_context():
        db.session.add(User(
            username="import-admin",
            full_name="Import Administrator",
            password_hash=generate_password_hash("test-password"),
        ))
        db.session.commit()
    yield app
    with app.app_context():
        db.session.remove()


@pytest.fixture
def client(app):
    client = app.test_client()
    with client.session_transaction() as session:
        session["user_id"] = 1
        session["full_name"] = "Import Administrator"
        session["csrf_token"] = "bulk-import-csrf"
    return client


def _preview(client, import_type, csv_text, filename="records.csv"):
    return client.post(
        "/imports/preview",
        data={
            "csrf_token": "bulk-import-csrf",
            "import_type": import_type,
            "csv_file": (BytesIO(csv_text.encode("utf-8")), filename),
        },
        content_type="multipart/form-data",
    )


def _confirm(client, response):
    match = re.search(rb'name="stage_token" value="([^"]+)"', response.data)
    assert match
    return client.post(
        "/imports/confirm",
        data={
            "csrf_token": "bulk-import-csrf",
            "stage_token": match.group(1).decode("ascii"),
        },
    )


def test_medicine_preview_does_not_write_until_confirmation(client, app):
    csv_text = (
        "name,category,manufacturer,unit,purchase_price,selling_price,reorder_level\n"
        "Preview Medicine,General,Example Labs,tablets,1.25,2.50,10\n"
    )
    preview = _preview(client, "medicines", csv_text)

    assert preview.status_code == 200
    assert b"Preview Medicine" in preview.data
    assert b"Ready" in preview.data
    with app.app_context():
        assert Medicine.query.count() == 0

    result = _confirm(client, preview)

    assert result.status_code == 200
    assert b"Imported successfully." in result.data
    with app.app_context():
        medicine = Medicine.query.filter_by(name="Preview Medicine").one()
        assert medicine.category == "General"
        assert medicine.description == ""


def test_medicine_duplicates_are_reported_and_existing_rows_are_unchanged(client, app):
    with app.app_context():
        db.session.add(Medicine(
            name="Existing Medicine",
            category="Original",
            manufacturer="Original Labs",
            unit="tablets",
            purchase_price=2,
            selling_price=3,
            reorder_level=5,
        ))
        db.session.commit()

    csv_text = (
        "name,category,manufacturer,unit,purchase_price,selling_price,reorder_level\n"
        "existing medicine,Changed,Changed Labs,tablets,1.00,2.00,1\n"
        "Duplicate Medicine,General,Example Labs,tablets,1.00,2.00,5\n"
        "Duplicate Medicine,General,Example Labs,tablets,1.00,2.00,5\n"
        "New Medicine,General,Example Labs,tablets,1.00,2.00,5\n"
    )
    preview = _preview(client, "medicines", csv_text)
    assert preview.status_code == 200
    assert b"already exists" in preview.data
    assert b"appears more than once" in preview.data

    result = _confirm(client, preview)
    assert result.status_code == 200
    with app.app_context():
        assert Medicine.query.count() == 2
        existing = Medicine.query.filter_by(name="Existing Medicine").one()
        assert existing.category == "Original"
        assert Medicine.query.filter_by(name="New Medicine").one()


def test_batch_import_matches_medicine_and_records_stock_movement(client, app):
    with app.app_context():
        medicine = Medicine(
            name="Batch Medicine",
            category="General",
            manufacturer="Example Labs",
            unit="tablets",
            purchase_price=1,
            selling_price=2,
            reorder_level=5,
        )
        db.session.add(medicine)
        db.session.flush()
        db.session.add(Batch(
            medicine_id=medicine.id,
            batch_number="EXISTING-BATCH",
            manufacturing_date=date(2026, 1, 1),
            expiry_date=date(2027, 1, 1),
            quantity_received=3,
            available_quantity=3,
            purchase_price=1.25,
        ))
        db.session.commit()

    csv_text = (
        "medicine_name,batch_number,manufacturing_date,expiry_date,quantity_received,purchase_price\n"
        "batch medicine,NEW-BATCH-1,2026-01-01,2027-01-01,12,1.25\n"
        "Batch Medicine,EXISTING-BATCH,2026-01-01,2027-01-01,99,1.25\n"
        "Unknown Medicine,NEW-BATCH-2,2026-01-01,2027-01-01,8,1.25\n"
        "Batch Medicine,DUP-BATCH,2026-01-01,2027-01-01,5,1.25\n"
        "Batch Medicine,DUP-BATCH,2026-01-01,2027-01-01,6,1.25\n"
    )
    preview = _preview(client, "batches", csv_text)
    assert preview.status_code == 200
    assert b"No existing medicine matches" in preview.data
    assert b"appears more than once" in preview.data

    result = _confirm(client, preview)
    assert result.status_code == 200
    with app.app_context():
        batch = Batch.query.filter_by(batch_number="NEW-BATCH-1").one()
        assert batch.medicine.name == "Batch Medicine"
        assert batch.quantity_received == batch.available_quantity == 12
        movement = StockMovement.query.filter_by(batch_id=batch.id).one()
        assert movement.movement_type == "IN"
        assert movement.quantity == 12
        existing = Batch.query.filter_by(batch_number="EXISTING-BATCH").one()
        assert existing.quantity_received == existing.available_quantity == 3
        assert Batch.query.filter_by(batch_number="DUP-BATCH").count() == 0


def test_batch_import_database_error_rolls_back_every_valid_row(client, app):
    with app.app_context():
        db.session.add(Medicine(
            name="Batch Medicine",
            category="General",
            manufacturer="Example Labs",
            unit="tablets",
            purchase_price=1,
            selling_price=2,
            reorder_level=5,
        ))
        db.session.commit()
        engine = db.engine

    csv_text = (
        "medicine_name,batch_number,manufacturing_date,expiry_date,quantity_received,purchase_price\n"
        "Batch Medicine,ROLLBACK-1,2026-01-01,2027-01-01,12,1.25\n"
    )
    preview = _preview(client, "batches", csv_text)
    assert preview.status_code == 200

    def fail_stock_movement_insert(connection, cursor, statement, parameters, context, executemany):
        if "insert into stock_movements" in statement.lower():
            raise IntegrityError(statement, parameters, RuntimeError("forced test failure"))

    event.listen(engine, "before_cursor_execute", fail_stock_movement_insert)
    try:
        result = _confirm(client, preview)
    finally:
        event.remove(engine, "before_cursor_execute", fail_stock_movement_insert)

    assert result.status_code == 200
    assert b"Import rolled back" in result.data
    with app.app_context():
        assert Batch.query.filter_by(batch_number="ROLLBACK-1").count() == 0
        assert StockMovement.query.count() == 0


@pytest.mark.parametrize(
    "batch_row",
    [
        "Batch Medicine,BAD-DATES,2027-01-01,2026-01-01,5,1.25",
        "Batch Medicine,BAD-QUANTITY,2026-01-01,2027-01-01,0,1.25",
        "Batch Medicine,BAD-PRICE,2026-01-01,2027-01-01,5,1.234",
    ],
)
def test_invalid_batch_rows_are_not_imported(client, app, batch_row):
    with app.app_context():
        db.session.add(Medicine(
            name="Batch Medicine",
            category="General",
            manufacturer="Example Labs",
            unit="tablets",
            purchase_price=1,
            selling_price=2,
            reorder_level=5,
        ))
        db.session.commit()

    csv_text = (
        "medicine_name,batch_number,manufacturing_date,expiry_date,quantity_received,purchase_price\n"
        + batch_row
        + "\n"
    )
    preview = _preview(client, "batches", csv_text)
    assert preview.status_code == 200
    assert b"Batch values are invalid" in preview.data

    with app.app_context():
        assert Batch.query.count() == 0

