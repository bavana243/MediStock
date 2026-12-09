import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import pytest
from flask import Flask
from werkzeug.security import generate_password_hash

from models.database import Batch, Medicine, Sale, SaleRequest, StockMovement, User, db
from routes.sales import sales_bp
from routes.dashboard import dashboard_bp
from routes.auth import auth_bp
from routes.medicines import medicines_bp
from routes.batches import batches_bp
from routes.expiry import expiry_bp
from routes.predictions import predictions_bp
from routes.reports import reports_bp


pytestmark = pytest.mark.skipif(
    not os.getenv("MEDISTOCK_MYSQL_TEST_DATABASE_URL"),
    reason="Separate MEDISTOCK_MYSQL_TEST_DATABASE_URL is not configured",
)


@pytest.fixture
def mysql_app():
    project_root = os.path.dirname(os.path.dirname(__file__))
    app = Flask(
        __name__,
        template_folder=os.path.join(project_root, "templates"),
        static_folder=os.path.join(project_root, "static"),
    )
    app.config.update(
        TESTING=True,
        SECRET_KEY="mysql-sales-test",
        SQLALCHEMY_DATABASE_URI=os.environ["MEDISTOCK_MYSQL_TEST_DATABASE_URL"],
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        WTF_CSRF_ENABLED=False,
    )
    db.init_app(app)
    app.register_blueprint(sales_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(medicines_bp)
    app.register_blueprint(batches_bp)
    app.register_blueprint(expiry_bp)
    app.register_blueprint(predictions_bp)
    app.register_blueprint(reports_bp)

    import secrets
    from flask import abort, request, session

    @app.before_request
    def ensure_csrf_token():
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_hex(32)
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            supplied = request.form.get("csrf_token") or request.headers.get("X-CSRFToken")
            if supplied != session["csrf_token"]:
                abort(400)

    @app.route("/login-test")
    def login_test():
        session["user_id"] = 1
        session["username"] = "mysql-test"
        return "ok"

    with app.app_context():
        db.drop_all()
        db.create_all()
        user = User(
            username="mysql-test",
            full_name="MySQL Test",
            password_hash=generate_password_hash("test-password"),
        )
        medicine = Medicine(
            name="MySQL Sale Test",
            category="Test",
            manufacturer="Test Labs",
            unit="tablets",
            purchase_price=10,
            selling_price=15,
            reorder_level=1,
        )
        db.session.add_all([user, medicine])
        db.session.flush()
        db.session.add(Batch(
            medicine_id=medicine.id,
            batch_number="MYSQL-FEFO",
            manufacturing_date=date.today(),
            expiry_date=date.today() + timedelta(days=30),
            quantity_received=5,
            available_quantity=5,
            purchase_price=10,
        ))
        db.session.commit()

    yield app

    with app.app_context():
        db.session.remove()


def post_sale(app, quantity, batch_id=None):
    client = app.test_client()
    client.get("/login-test")
    page = client.get("/sales")
    token = re.search(
        r'name="request_token" value="([^"]+)"', page.get_data(as_text=True)
    ).group(1)
    with client.session_transaction() as session:
        csrf = session["csrf_token"]
    data = {
        "medicine_id": "1",
        "quantity": str(quantity),
        "sale_date": date.today().isoformat(),
        "request_token": token,
        "csrf_token": csrf,
    }
    if batch_id is not None:
        data["batch_id"] = str(batch_id)
    return client.post("/sales", data=data)


def test_mysql_crafted_batch_id_cannot_bypass_fefo(mysql_app):
    with mysql_app.app_context():
        late_batch_id = Batch.query.one().id
    post_sale(mysql_app, 3, batch_id=late_batch_id)
    with mysql_app.app_context():
        assert Sale.query.count() == 1
        assert StockMovement.query.count() == 1
        assert Batch.query.one().available_quantity == 2


def test_mysql_duplicate_token_preserves_idempotency(mysql_app):
    client = mysql_app.test_client()
    client.get("/login-test")
    page = client.get("/sales")
    token = re.search(
        r'name="request_token" value="([^"]+)"', page.get_data(as_text=True)
    ).group(1)
    with client.session_transaction() as session:
        csrf = session["csrf_token"]
    data = {
        "medicine_id": "1",
        "quantity": "2",
        "sale_date": date.today().isoformat(),
        "request_token": token,
        "csrf_token": csrf,
    }
    assert client.post("/sales", data=data).status_code == 302
    assert client.post("/sales", data=data).status_code == 200
    with mysql_app.app_context():
        assert Sale.query.count() == 1
        assert SaleRequest.query.count() == 1
        assert Batch.query.one().available_quantity == 3


def test_mysql_concurrent_sales_do_not_oversell(mysql_app):
    barrier = threading.Barrier(2)

    def submit():
        barrier.wait()
        return post_sale(mysql_app, 5)

    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(lambda _: submit(), range(2)))

    successes = sum(response.status_code == 302 for response in responses)
    with mysql_app.app_context():
        assert successes == 1
        assert Sale.query.count() == 1
        assert sum(sale.quantity for sale in Sale.query.all()) == 5
        assert Batch.query.one().available_quantity == 0
