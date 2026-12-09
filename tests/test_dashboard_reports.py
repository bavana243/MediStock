import csv
import json
import re
from datetime import date, timedelta
from decimal import Decimal
from io import StringIO

import pytest

from app import create_app
from models.database import Batch, Medicine, Sale, StockMovement, User, db


@pytest.fixture
def app():
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
    })
    with app.app_context():
        db.session.add(User(
            username="reports-admin",
            full_name="Reports Test Admin",
            password_hash="test-password-hash",
        ))
        db.session.commit()
    yield app
    with app.app_context():
        db.session.remove()


@pytest.fixture
def client(app):
    return app.test_client()


def authenticate(client):
    with client.session_transaction() as session:
        session["user_id"] = 1
        session["full_name"] = "Reports Test Admin"
        session["csrf_token"] = "reports-test-csrf"


def add_reporting_data(app):
    with app.app_context():
        low_stock_medicine = Medicine(
            name="Low Stock Medicine",
            category="Test",
            manufacturer="Test Labs",
            unit="tablets",
            purchase_price=5,
            selling_price=10,
            reorder_level=10,
        )
        regular_medicine = Medicine(
            name="Regular Stock Medicine",
            category="Test",
            manufacturer="Test Labs",
            unit="tablets",
            purchase_price=8,
            selling_price=15,
            reorder_level=5,
        )
        db.session.add_all([low_stock_medicine, regular_medicine])
        db.session.flush()

        expired_batch = Batch(
            medicine_id=low_stock_medicine.id,
            batch_number="REPORT-EXPIRED",
            manufacturing_date=date.today() - timedelta(days=365),
            expiry_date=date.today() - timedelta(days=1),
            quantity_received=5,
            available_quantity=2,
            purchase_price=5,
        )
        expiring_batch = Batch(
            medicine_id=low_stock_medicine.id,
            batch_number="REPORT-EXPIRING",
            manufacturing_date=date.today() - timedelta(days=30),
            expiry_date=date.today() + timedelta(days=5),
            quantity_received=8,
            available_quantity=5,
            purchase_price=5,
        )
        regular_batch = Batch(
            medicine_id=regular_medicine.id,
            batch_number="REPORT-REGULAR",
            manufacturing_date=date.today() - timedelta(days=30),
            expiry_date=date.today() + timedelta(days=90),
            quantity_received=20,
            available_quantity=20,
            purchase_price=8,
        )
        db.session.add_all([expired_batch, expiring_batch, regular_batch])
        db.session.flush()

        sale_date = date.today() - timedelta(days=1)
        db.session.add_all([
            Sale(
                medicine_id=low_stock_medicine.id,
                batch_id=expiring_batch.id,
                quantity=2,
                unit_price=10,
                total_amount=20,
                sale_date=sale_date,
            ),
            Sale(
                medicine_id=low_stock_medicine.id,
                batch_id=expiring_batch.id,
                quantity=1,
                unit_price=10,
                total_amount=10,
                sale_date=sale_date,
            ),
        ])
        db.session.commit()


def parse_csv_response(response, filename):
    assert response.status_code == 200
    assert response.mimetype == "text/csv"
    assert f'filename="{filename}"' in response.headers["Content-Disposition"]
    return list(csv.reader(StringIO(response.get_data(as_text=True))))


def parse_script_json(page, variable):
    match = re.search(
        rf"window\.{variable}=(.*?);",
        page.get_data(as_text=True),
        re.DOTALL,
    )
    assert match
    return json.loads(match.group(1))


def test_dashboard_charts_and_expiry_summary_use_database_data(client, app):
    add_reporting_data(app)
    authenticate(client)

    response = client.get("/dashboard")

    assert response.status_code == 200
    assert b'id="stockChart"' in response.data
    assert b'id="demandChart"' in response.data
    assert b'id="salesTrendChart"' in response.data
    assert b'id="lowStockChart"' in response.data
    stock_distribution = parse_script_json(response, "stockDistribution")
    assert stock_distribution == [
        {"name": "Low Stock Medicine", "quantity": 7},
        {"name": "Regular Stock Medicine", "quantity": 20},
    ]
    sales_trend = parse_script_json(response, "salesTrend")
    assert sales_trend["has_data"] is True
    assert sales_trend["quantities"][-2] == 3
    low_stock_data = parse_script_json(response, "lowStockData")
    assert low_stock_data == [{
        "name": "Low Stock Medicine",
        "stock": 7,
        "reorder_level": 10,
    }]
    assert b"Batches expiring within 30 days" in response.data
    assert b"1</strong><small>5 units remaining" in response.data
    assert b"Expired batches with stock" in response.data
    assert b"2 units remaining" in response.data


def test_dashboard_handles_empty_database(client):
    authenticate(client)

    response = client.get("/dashboard")

    assert response.status_code == 200
    assert b"No medicine inventory to display." in response.data
    assert b"No sales recorded in the last 30 days." in response.data
    assert b"No medicines are at or below their reorder level." in response.data
    assert b"0 units remaining" in response.data


def test_sales_csv_rows_and_totals_match_database(client, app):
    add_reporting_data(app)
    authenticate(client)

    rows = parse_csv_response(
        client.get("/reports/export/sales.csv"),
        "sales.csv",
    )

    assert rows[0] == ["Date", "Medicine", "Batch", "Quantity", "Unit Price", "Total"]
    assert rows[-1] == ["TOTAL", "", "", "3", "", "30.00"]
    with app.app_context():
        assert int(rows[-1][3]) == sum(sale.quantity for sale in Sale.query.all())
        assert Decimal(rows[-1][5]) == sum(
            (sale.total_amount for sale in Sale.query.all()),
            Decimal("0.00"),
        )


def test_inventory_csv_totals_match_database(client, app):
    add_reporting_data(app)
    authenticate(client)

    rows = parse_csv_response(
        client.get("/reports/export/inventory.csv"),
        "inventory.csv",
    )

    assert rows[0] == ["Medicine", "Category", "Available Stock", "Reorder Level"]
    assert rows[-1] == ["TOTAL", "", "27", "15"]
    with app.app_context():
        medicines = Medicine.query.all()
        assert int(rows[-1][2]) == sum(medicine.available_quantity for medicine in medicines)
        assert int(rows[-1][3]) == sum(medicine.reorder_level for medicine in medicines)


def test_expiry_csv_includes_statuses_and_database_totals(client, app):
    add_reporting_data(app)
    authenticate(client)

    rows = parse_csv_response(
        client.get("/reports/export/expiry.csv"),
        "expiry.csv",
    )

    assert rows[0] == [
        "Medicine",
        "Batch",
        "Expiry Date",
        "Days Until Expiry",
        "Status",
        "Available Quantity",
    ]
    assert {row[4] for row in rows[1:-1]} == {
        "Expired",
        "Expiring within 30 days",
        "Not expiring soon",
    }
    assert rows[-1] == ["TOTAL", "", "", "", "", "27"]
    with app.app_context():
        active_batches = Batch.query.filter(Batch.available_quantity > 0).all()
        assert int(rows[-1][5]) == sum(
            batch.available_quantity for batch in active_batches
        )


def test_csv_exports_handle_empty_database(client):
    authenticate(client)

    sales = parse_csv_response(
        client.get("/reports/export/sales.csv"),
        "sales.csv",
    )
    inventory = parse_csv_response(
        client.get("/reports/export/inventory.csv"),
        "inventory.csv",
    )
    expiry = parse_csv_response(
        client.get("/reports/export/expiry.csv"),
        "expiry.csv",
    )

    assert sales[-1] == ["TOTAL", "", "", "0", "", "0.00"]
    assert inventory[-1] == ["TOTAL", "", "0", "0"]
    assert expiry[-1] == ["TOTAL", "", "", "", "", "0"]


def test_csv_exports_neutralize_spreadsheet_formulas(client, app):
    add_reporting_data(app)
    authenticate(client)
    with app.app_context():
        medicine = Medicine.query.filter_by(name="Low Stock Medicine").one()
        medicine.name = "=1+1"
        medicine.category = " @SUM(1,1)"
        batch = Batch.query.filter_by(batch_number="REPORT-EXPIRING").one()
        batch.batch_number = "=2+3"
        db.session.add(StockMovement(
            medicine_id=medicine.id,
            batch_id=batch.id,
            movement_type="IN",
            quantity=1,
            reference="\t=4+5",
        ))
        db.session.commit()

    inventory = parse_csv_response(
        client.get("/reports/export/inventory.csv"),
        "inventory.csv",
    )
    sales = parse_csv_response(
        client.get("/reports/export/sales.csv"),
        "sales.csv",
    )
    movements = parse_csv_response(
        client.get("/reports/export/movements.csv"),
        "movements.csv",
    )

    assert ["'=1+1", "' @SUM(1,1)", "7", "10"] in inventory
    assert any(row[1:3] == ["'=1+1", "'=2+3"] for row in sales[1:-1])
    assert any(row[-1] == "'\t=4+5" for row in movements[1:])


def test_reports_page_exposes_expiry_csv_download(client):
    authenticate(client)

    response = client.get("/reports")

    assert response.status_code == 200
    assert b"Expiry report" in response.data
    assert b"/reports/export/expiry.csv" in response.data
