from flask import Blueprint, redirect, render_template, session, url_for

from models.database import Medicine
from ml.demand_prediction import prediction_rows


predictions_bp = Blueprint("predictions", __name__)


@predictions_bp.before_request
def require_login():
    if "user_id" not in session:
        return redirect(url_for("auth.login"))


@predictions_bp.route("/predictions")
def index():
    medicines = Medicine.query.order_by(Medicine.name).all()
    predictions, model_info = prediction_rows(medicines)
    return render_template(
        "predictions.html",
        predictions=predictions,
        model_info=model_info,
    )
