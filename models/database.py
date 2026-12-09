from datetime import datetime, timezone

from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash


db = SQLAlchemy()


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    full_name = db.Column(db.String(120), nullable=False)
    role = db.Column(db.String(30), nullable=False, default="administrator")
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class Medicine(db.Model):
    __tablename__ = "medicines"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(160), unique=True, nullable=False)
    category = db.Column(db.String(80), nullable=False)
    manufacturer = db.Column(db.String(160), nullable=False)
    description = db.Column(db.Text)
    unit = db.Column(db.String(30), nullable=False, default="tablets")
    purchase_price = db.Column(db.Numeric(10, 2), nullable=False)
    selling_price = db.Column(db.Numeric(10, 2), nullable=False)
    reorder_level = db.Column(db.Integer, nullable=False, default=10)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    batches = db.relationship(
        "Batch", back_populates="medicine", cascade="save-update"
    )
    sales = db.relationship("Sale", back_populates="medicine")

    @property
    def available_quantity(self):
        return sum(batch.available_quantity for batch in self.batches)


class Batch(db.Model):
    __tablename__ = "batches"

    id = db.Column(db.Integer, primary_key=True)
    medicine_id = db.Column(
        db.Integer, db.ForeignKey("medicines.id"), nullable=False, index=True
    )
    batch_number = db.Column(db.String(80), unique=True, nullable=False)
    manufacturing_date = db.Column(db.Date, nullable=False)
    expiry_date = db.Column(db.Date, nullable=False)
    quantity_received = db.Column(db.Integer, nullable=False)
    available_quantity = db.Column(db.Integer, nullable=False)
    purchase_price = db.Column(db.Numeric(10, 2), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    medicine = db.relationship("Medicine", back_populates="batches")
    sales = db.relationship("Sale", back_populates="batch")


class Sale(db.Model):
    __tablename__ = "sales"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id"), nullable=True, index=True
    )
    sale_request_id = db.Column(
        db.Integer, db.ForeignKey("sale_requests.id"), nullable=True, index=True
    )
    medicine_id = db.Column(
        db.Integer, db.ForeignKey("medicines.id"), nullable=False, index=True
    )
    batch_id = db.Column(
        db.Integer, db.ForeignKey("batches.id"), nullable=False, index=True
    )
    quantity = db.Column(db.Integer, nullable=False)
    unit_price = db.Column(db.Numeric(10, 2), nullable=False)
    total_amount = db.Column(db.Numeric(12, 2), nullable=False)
    sale_date = db.Column(db.Date, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    medicine = db.relationship("Medicine", back_populates="sales")
    batch = db.relationship("Batch", back_populates="sales")
    user = db.relationship("User")
    sale_request = db.relationship(
        "SaleRequest",
        back_populates="sales",
        foreign_keys=[sale_request_id],
    )


class SaleRequest(db.Model):
    __tablename__ = "sale_requests"

    id = db.Column(db.Integer, primary_key=True)
    request_token = db.Column(db.String(128), unique=True, nullable=False)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id"), nullable=True, index=True
    )
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    user = db.relationship("User")
    sales = db.relationship(
        "Sale",
        back_populates="sale_request",
        foreign_keys="Sale.sale_request_id",
    )


class StockMovement(db.Model):
    __tablename__ = "stock_movements"

    id = db.Column(db.Integer, primary_key=True)
    medicine_id = db.Column(
        db.Integer, db.ForeignKey("medicines.id"), nullable=False, index=True
    )
    batch_id = db.Column(db.Integer, db.ForeignKey("batches.id"))
    movement_type = db.Column(db.String(30), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    reference = db.Column(db.String(120))
    notes = db.Column(db.String(255))
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)


def seed_demo_admin_if_empty(app):
    if User.query.first():
        return

    demo_password = app.config.get("DEMO_ADMIN_PASSWORD")
    if not demo_password:
        return
    db.session.add(
        User(
            username="admin",
            full_name="Demo Administrator",
            role="administrator",
            password_hash=generate_password_hash(demo_password),
        )
    )
    db.session.commit()
