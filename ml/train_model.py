from models.database import db


def train_all_models(app):
    """Training is performed locally on demand in demand_prediction.py.
    This entry point is kept for CLI-oriented retraining workflows.
    """
    with app.app_context():
        from ml.demand_prediction import prediction_rows
        from models.database import Medicine
        predictions, model_info = prediction_rows(
            Medicine.query.order_by(Medicine.name).all()
        )
        return len(predictions), model_info
