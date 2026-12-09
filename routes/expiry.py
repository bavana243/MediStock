from flask import Blueprint, redirect, render_template, session, url_for

from models.database import Batch
from services.expiry_service import expiry_risk


expiry_bp = Blueprint("expiry", __name__)


@expiry_bp.before_request
def require_login():
    if "user_id" not in session:
        return redirect(url_for("auth.login"))


@expiry_bp.route("/expiry")
def index():
    batches = Batch.query.filter(Batch.available_quantity > 0).order_by(Batch.expiry_date).all()
    rows = []
    for batch in batches:
        risk, unsold = expiry_risk(batch, 0)
        rows.append({"batch": batch, "risk": risk, "estimated_unsold": unsold})
    return render_template("expiry.html", rows=rows)
