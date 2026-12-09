from datetime import date, timedelta
from types import SimpleNamespace

import pandas as pd
import pytest

from app import create_app
from ml import demand_prediction
from ml.data_preprocessing import sales_dataframe
from models.database import Batch, Medicine, Sale, db


@pytest.fixture
def app():
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
    })
    yield app
    with app.app_context():
        db.session.remove()


def daily_history(days, quantities):
    dates = pd.date_range(end=pd.Timestamp(date.today()), periods=days, freq="D")
    return pd.DataFrame({
        "medicine_id": [1] * days,
        "date": dates,
        "quantity": quantities,
    })


def test_random_forest_forecasts_next_7_and_30_days(monkeypatch):
    history = daily_history(
        90,
        [5 + day % 4 for day in range(90)],
    )
    monkeypatch.setattr(
        demand_prediction,
        "sales_dataframe",
        lambda medicine_id: history.copy(),
    )
    medicine = SimpleNamespace(id=1, name="Test Medicine", available_quantity=10)

    predictions, model_info = demand_prediction.prediction_rows([medicine])

    prediction = predictions[0]
    assert prediction["method"] == "Random Forest"
    assert prediction["demand_7"] >= 0
    assert prediction["demand_30"] >= prediction["demand_7"]
    assert prediction["recommended_reorder"] >= 0
    assert model_info["evaluations"][0]["medicine"] == "Test Medicine"
    assert model_info["evaluations"][0]["mae"] >= 0
    assert model_info["evaluations"][0]["rmse"] >= 0


def test_random_forest_validation_uses_chronological_split(monkeypatch):
    history = daily_history(90, list(range(1, 91)))
    fit_targets = []

    class TrackingRegressor:
        def __init__(self, **kwargs):
            pass

        def fit(self, features, targets):
            fit_targets.append(list(targets))
            return self

        def predict(self, features):
            return [0.0] * len(features)

    monkeypatch.setattr(
        demand_prediction,
        "sales_dataframe",
        lambda medicine_id: history.copy(),
    )
    monkeypatch.setattr(
        demand_prediction,
        "RandomForestRegressor",
        TrackingRegressor,
    )
    medicine = SimpleNamespace(id=1, name="Test Medicine", available_quantity=0)

    predictions, _ = demand_prediction.prediction_rows([medicine])

    assert predictions[0]["method"] == "Random Forest"
    assert fit_targets[0] == list(range(31, 79))
    assert fit_targets[1] == list(range(31, 91))


def test_insufficient_history_uses_seven_day_moving_average(monkeypatch):
    history = daily_history(20, [0] * 13 + list(range(1, 8)))
    monkeypatch.setattr(
        demand_prediction,
        "sales_dataframe",
        lambda medicine_id: history.copy(),
    )
    medicine = SimpleNamespace(id=1, name="New Medicine", available_quantity=20)

    predictions, model_info = demand_prediction.prediction_rows([medicine])

    prediction = predictions[0]
    assert prediction["method"] == "Moving Average"
    assert prediction["demand_7"] == 28
    assert prediction["demand_30"] == 120
    assert prediction["recommended_reorder"] == 112
    assert model_info["evaluations"] == []


def test_no_sales_history_returns_zero_demand_safely(monkeypatch):
    empty_history = pd.DataFrame(columns=["medicine_id", "date", "quantity"])
    monkeypatch.setattr(
        demand_prediction,
        "sales_dataframe",
        lambda medicine_id: empty_history.copy(),
    )
    medicine = SimpleNamespace(id=1, name="No Sales Medicine", available_quantity=5)

    predictions, model_info = demand_prediction.prediction_rows([medicine])

    assert predictions == [{
        "medicine_id": 1,
        "name": "No Sales Medicine",
        "stock": 5,
        "demand_7": 0,
        "demand_30": 0,
        "recommended_reorder": 0,
        "prediction_date": date.today(),
        "method": "Moving Average",
    }]
    assert model_info["evaluations"] == []


def test_sales_dataframe_aggregates_and_zero_fills_database_history(app):
    with app.app_context():
        medicine = Medicine(
            name="Database History Medicine",
            category="Test",
            manufacturer="Test Labs",
            unit="tablets",
            purchase_price=10,
            selling_price=15,
            reorder_level=5,
        )
        db.session.add(medicine)
        db.session.flush()
        batch = Batch(
            medicine_id=medicine.id,
            batch_number="PREDICTION-001",
            manufacturing_date=date.today() - timedelta(days=30),
            expiry_date=date.today() + timedelta(days=365),
            quantity_received=100,
            available_quantity=100,
            purchase_price=10,
        )
        db.session.add(batch)
        db.session.flush()

        first_sale_date = date.today() - timedelta(days=3)
        recent_sale_date = date.today() - timedelta(days=1)
        db.session.add_all([
            Sale(
                medicine_id=medicine.id,
                batch_id=batch.id,
                quantity=2,
                unit_price=15,
                total_amount=30,
                sale_date=first_sale_date,
            ),
            Sale(
                medicine_id=medicine.id,
                batch_id=batch.id,
                quantity=3,
                unit_price=15,
                total_amount=45,
                sale_date=first_sale_date,
            ),
            Sale(
                medicine_id=medicine.id,
                batch_id=batch.id,
                quantity=4,
                unit_price=15,
                total_amount=60,
                sale_date=recent_sale_date,
            ),
            Sale(
                medicine_id=medicine.id,
                batch_id=batch.id,
                quantity=99,
                unit_price=15,
                total_amount=1485,
                sale_date=date.today() + timedelta(days=1),
            ),
        ])
        db.session.commit()

        frame = sales_dataframe(medicine.id)

    assert frame["quantity"].tolist() == [5, 0, 4, 0]
    assert frame["date"].dt.date.tolist() == [
        first_sale_date,
        first_sale_date + timedelta(days=1),
        recent_sale_date,
        date.today(),
    ]
