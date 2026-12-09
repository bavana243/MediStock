from datetime import date

from models.database import Batch
from ml.demand_prediction import prediction_rows


def build_stock_alerts(medicines):
    alerts = []
    predictions, _ = prediction_rows(medicines)
    predicted_by_id = {row["medicine_id"]: row for row in predictions}

    for medicine in medicines:
        if medicine.available_quantity <= medicine.reorder_level:
            alerts.append({
                "type": "Low stock",
                "medicine": medicine.name,
                "batch": "",
                "message": f"Only {medicine.available_quantity} units remain.",
                "date": date.today(),
                "action": "Create a purchase/reorder batch.",
            })
        prediction = predicted_by_id.get(medicine.id)
        if prediction and prediction["recommended_reorder"] > 0:
            alerts.append({
                "type": "Demand shortage",
                "medicine": medicine.name,
                "batch": "",
                "message": f"Predicted 30-day demand is {prediction['demand_30']} units.",
                "date": date.today(),
                "action": "Consider reordering.",
            })

    for batch in Batch.query.all():
        if batch.available_quantity <= 0:
            continue
        remaining = (batch.expiry_date - date.today()).days
        if remaining < 0:
            alerts.append({
                "type": "Expired",
                "medicine": batch.medicine.name,
                "batch": batch.batch_number,
                "message": "Batch has expired and has remaining stock.",
                "date": date.today(),
                "action": "Remove or quarantine the batch.",
            })
        elif remaining <= 30:
            alerts.append({
                "type": "Near expiry",
                "medicine": batch.medicine.name,
                "batch": batch.batch_number,
                "message": f"Batch expires in {remaining} days.",
                "date": date.today(),
                "action": "Prioritize FEFO selling.",
            })
    return alerts
