import csv
from datetime import date, timedelta
from decimal import Decimal
from io import StringIO

from flask import Blueprint, Response, redirect, render_template, session, url_for

from models.database import Batch, Medicine, Sale, StockMovement, db
from ml.demand_prediction import prediction_rows


reports_bp = Blueprint("reports", __name__)


def _csv_safe_cell(value):
    if isinstance(value, str) and value.lstrip(" \t\r\n").startswith(
        ("=", "+", "-", "@")
    ):
        return "'" + value
    return value


def _write_csv_row(writer, values):
    writer.writerow([_csv_safe_cell(value) for value in values])


@reports_bp.before_request
def require_login():
    if "user_id" not in session:
        return redirect(url_for("auth.login"))


@reports_bp.route("/reports")
def index():
    medicines = Medicine.query.order_by(Medicine.name).all()
    predictions, model_info = prediction_rows(medicines)
    return render_template(
        "reports.html",
        predictions=predictions,
        model_info=model_info,
    )


@reports_bp.route("/alerts")
def alerts():
    from models.database import Medicine
    from services.alert_service import build_stock_alerts
    alerts = build_stock_alerts(Medicine.query.order_by(Medicine.name).all())
    return render_template("alerts.html", alerts=alerts)


@reports_bp.route("/reports/export/<report_name>.csv")
def export(report_name):
    output = StringIO()
    writer = csv.writer(output)

    if report_name == "inventory":
        _write_csv_row(writer, ["Medicine", "Category", "Available Stock", "Reorder Level"])
        medicines = Medicine.query.order_by(Medicine.name).all()
        for medicine in medicines:
            _write_csv_row(writer, [
                medicine.name,
                medicine.category,
                medicine.available_quantity,
                medicine.reorder_level,
            ])
        _write_csv_row(writer, [
            "TOTAL",
            "",
            sum(medicine.available_quantity for medicine in medicines),
            sum(medicine.reorder_level for medicine in medicines),
        ])
    elif report_name == "sales":
        _write_csv_row(writer, ["Date", "Medicine", "Batch", "Quantity", "Unit Price", "Total"])
        sales = Sale.query.order_by(Sale.sale_date, Sale.id).all()
        for sale in sales:
            _write_csv_row(writer, [
                sale.sale_date,
                sale.medicine.name,
                sale.batch.batch_number,
                sale.quantity,
                sale.unit_price,
                sale.total_amount,
            ])
        _write_csv_row(writer, [
            "TOTAL",
            "",
            "",
            sum(sale.quantity for sale in sales),
            "",
            sum((sale.total_amount for sale in sales), Decimal("0.00")),
        ])
    elif report_name == "expiry":
        _write_csv_row(writer, [
            "Medicine",
            "Batch",
            "Expiry Date",
            "Days Until Expiry",
            "Status",
            "Available Quantity",
        ])
        today = date.today()
        expiring_batches = (
            Batch.query.filter(Batch.available_quantity > 0)
            .order_by(Batch.expiry_date, Batch.id)
            .all()
        )
        for batch in expiring_batches:
            days_until_expiry = (batch.expiry_date - today).days
            if days_until_expiry < 0:
                status = "Expired"
            elif batch.expiry_date <= today + timedelta(days=30):
                status = "Expiring within 30 days"
            else:
                status = "Not expiring soon"
            _write_csv_row(writer, [
                batch.medicine.name,
                batch.batch_number,
                batch.expiry_date,
                days_until_expiry,
                status,
                batch.available_quantity,
            ])
        _write_csv_row(writer, [
            "TOTAL",
            "",
            "",
            "",
            "",
            sum(batch.available_quantity for batch in expiring_batches),
        ])
    elif report_name == "movements":
        _write_csv_row(writer, ["Date", "Medicine", "Type", "Quantity", "Reference"])
        for movement in StockMovement.query.order_by(StockMovement.created_at):
            med = db.session.get(Medicine, movement.medicine_id)
            _write_csv_row(writer, [
                movement.created_at,
                med.name if med else "",
                movement.movement_type,
                movement.quantity,
                movement.reference,
            ])
    else:
        return Response("Unknown report", status=404)

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="{report_name}.csv"'
        },
    )
