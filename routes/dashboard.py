from datetime import date, timedelta

from flask import Blueprint, redirect, render_template, session, url_for
from sqlalchemy import func

from models.database import Medicine, Sale, db
from services.inventory_service import inventory_summary
from services.expiry_service import expiry_batches
from services.alert_service import build_stock_alerts
from ml.demand_prediction import prediction_rows


dashboard_bp = Blueprint("dashboard", __name__)


@dashboard_bp.before_request
def require_login():
    if "user_id" not in session:
        return redirect(url_for("auth.login"))


@dashboard_bp.route("/")
@dashboard_bp.route("/dashboard")
def index():
    today = date.today()
    medicines = Medicine.query.order_by(Medicine.name).all()
    summary = inventory_summary(medicines)
    expiring = expiry_batches(30)
    expired = expiry_batches(0, include_expired=True)
    alerts = build_stock_alerts(medicines)
    predictions, model_info = prediction_rows(medicines)

    sales_start = today - timedelta(days=29)
    sales_by_date = (
        db.session.query(Sale.sale_date, func.sum(Sale.quantity))
        .filter(Sale.sale_date >= sales_start, Sale.sale_date <= today)
        .group_by(Sale.sale_date)
        .order_by(Sale.sale_date)
        .all()
    )
    sales_quantities = {sale_date: int(quantity) for sale_date, quantity in sales_by_date}
    sales_dates = [sales_start + timedelta(days=offset) for offset in range(30)]

    sales = (
        Sale.query.order_by(Sale.sale_date.desc(), Sale.id.desc())
        .limit(8)
        .all()
    )

    stock_distribution = [
        {"name": medicine.name, "quantity": medicine.available_quantity}
        for medicine in medicines
    ]
    low_stock_distribution = [
        {
            "name": medicine.name,
            "stock": medicine.available_quantity,
            "reorder_level": medicine.reorder_level,
        }
        for medicine in medicines
        if medicine.available_quantity <= medicine.reorder_level
    ]
    expiry_summary = {
        "expiring_batches": len(expiring),
        "expiring_units": sum(batch.available_quantity for batch in expiring),
        "expired_batches": len(expired),
        "expired_units": sum(batch.available_quantity for batch in expired),
    }

    return render_template(
        "dashboard.html",
        summary=summary,
        expiring=expiring,
        expired=expired,
        expiry_summary=expiry_summary,
        alerts=alerts[:8],
        predictions=predictions[:5],
        model_info=model_info,
        sales=sales,
        stock_distribution=stock_distribution,
        low_stock_distribution=low_stock_distribution,
        sales_trend={
            "labels": [sale_date.isoformat() for sale_date in sales_dates],
            "quantities": [sales_quantities.get(sale_date, 0) for sale_date in sales_dates],
            "has_data": bool(sales_by_date),
        },
    )
