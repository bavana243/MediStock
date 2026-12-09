from datetime import date

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error

from ml.data_preprocessing import create_features, sales_dataframe


SAFETY_STOCK_DAYS = 3
MIN_HISTORY_DAYS = 60
MIN_SALES_DAYS = 7
FEATURE_WARMUP_DAYS = 30
FORECAST_HORIZON_DAYS = 30
FEATURE_COLUMNS = [
    "lag_1",
    "lag_7",
    "lag_14",
    "lag_30",
    "rolling_7",
    "day_of_week",
    "month",
    "trend",
]


def _has_sufficient_history(frame):
    return (
        len(frame) >= MIN_HISTORY_DAYS
        and int(frame["quantity"].gt(0).sum()) >= MIN_SALES_DAYS
    )


def _forecast_with_random_forest(frame):
    featured = create_features(frame)
    trainable = featured.iloc[FEATURE_WARMUP_DAYS:].reset_index(drop=True)
    split = min(max(int(len(trainable) * 0.8), 1), len(trainable) - 1)
    training = trainable.iloc[:split]
    validation = trainable.iloc[split:]

    model = RandomForestRegressor(
        n_estimators=100,
        random_state=42,
        min_samples_leaf=2,
    )
    model.fit(training[FEATURE_COLUMNS], training["quantity"])
    validation_predictions = model.predict(validation[FEATURE_COLUMNS])
    mae = float(mean_absolute_error(validation["quantity"], validation_predictions))
    rmse = float(
        np.sqrt(mean_squared_error(validation["quantity"], validation_predictions))
    )

    model.fit(trainable[FEATURE_COLUMNS], trainable["quantity"])
    history = frame[["medicine_id", "date", "quantity"]].reset_index(drop=True).copy()
    medicine_id = history.iloc[0]["medicine_id"]
    future_dates = pd.date_range(
        start=history["date"].iloc[-1] + pd.Timedelta(days=1),
        periods=FORECAST_HORIZON_DAYS,
        freq="D",
    )
    forecasts = []

    for future_date in future_dates:
        next_day = pd.DataFrame([{
            "medicine_id": medicine_id,
            "date": future_date,
            "quantity": 0.0,
        }])
        forecast_features = create_features(
            pd.concat([history, next_day], ignore_index=True)
        ).iloc[[-1]][FEATURE_COLUMNS]
        predicted_quantity = max(float(model.predict(forecast_features)[0]), 0.0)
        forecasts.append(predicted_quantity)
        next_day.loc[0, "quantity"] = predicted_quantity
        history = pd.concat([history, next_day], ignore_index=True)

    return forecasts, mae, rmse


def prediction_rows(medicines):
    rows = []
    evaluations = []

    for medicine in medicines:
        frame = sales_dataframe(medicine.id)
        if frame.empty:
            daily_rate = 0.0
            forecasts = [daily_rate] * FORECAST_HORIZON_DAYS
            method = "Moving Average"
        else:
            frame = frame.sort_values("date").reset_index(drop=True)
            if _has_sufficient_history(frame):
                forecasts, mae, rmse = _forecast_with_random_forest(frame)
                evaluations.append({
                    "medicine": medicine.name,
                    "mae": round(mae, 2),
                    "rmse": round(rmse, 2),
                })
                method = "Random Forest"
            else:
                daily_rate = max(
                    float(frame.tail(7)["quantity"].sum()) / 7,
                    0.0,
                )
                forecasts = [daily_rate] * FORECAST_HORIZON_DAYS
                method = "Moving Average"

        demand_7 = int(round(sum(forecasts[:7])))
        demand_30 = int(round(sum(forecasts)))
        forecast_daily_rate = sum(forecasts) / FORECAST_HORIZON_DAYS
        safety_stock = int(round(forecast_daily_rate * SAFETY_STOCK_DAYS))
        reorder = max(demand_30 + safety_stock - medicine.available_quantity, 0)

        rows.append({
            "medicine_id": medicine.id,
            "name": medicine.name,
            "stock": medicine.available_quantity,
            "demand_7": demand_7,
            "demand_30": demand_30,
            "recommended_reorder": reorder,
            "prediction_date": date.today(),
            "method": method,
        })

    model_info = {
        "safety_stock_days": SAFETY_STOCK_DAYS,
        "evaluations": evaluations,
        "demonstration": not evaluations,
    }
    return rows, model_info
