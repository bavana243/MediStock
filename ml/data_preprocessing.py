from datetime import date

import pandas as pd
from sqlalchemy import func

from models.database import Sale, db


def sales_dataframe(medicine_id=None):
    query = db.session.query(
        Sale.medicine_id.label("medicine_id"),
        Sale.sale_date.label("date"),
        func.sum(Sale.quantity).label("quantity"),
    ).filter(Sale.sale_date <= date.today())
    if medicine_id is not None:
        query = query.filter(Sale.medicine_id == medicine_id)

    rows = (
        query.group_by(Sale.medicine_id, Sale.sale_date)
        .order_by(Sale.medicine_id, Sale.sale_date)
        .all()
    )
    if not rows:
        return pd.DataFrame(columns=["medicine_id", "date", "quantity"])

    frame = pd.DataFrame(rows, columns=["medicine_id", "date", "quantity"])
    frame["date"] = pd.to_datetime(frame["date"])
    today = pd.Timestamp(date.today())
    daily_frames = []
    for current_medicine_id, group in frame.groupby("medicine_id", sort=True):
        group = group.set_index("date").sort_index()
        days = pd.date_range(
            start=group.index.min(),
            end=today,
            freq="D",
            name="date",
        )
        daily = group.reindex(days, fill_value=0)
        daily["medicine_id"] = current_medicine_id
        daily_frames.append(
            daily.reset_index()[["medicine_id", "date", "quantity"]]
        )
    return pd.concat(daily_frames, ignore_index=True)


def create_features(frame):
    if frame.empty:
        return frame
    frame = frame.copy()
    frame["lag_1"] = frame.groupby("medicine_id")["quantity"].shift(1)
    frame["lag_7"] = frame.groupby("medicine_id")["quantity"].transform(
        lambda values: values.shift(1).rolling(7, min_periods=1).sum()
    )
    frame["lag_14"] = frame.groupby("medicine_id")["quantity"].transform(
        lambda values: values.shift(1).rolling(14, min_periods=1).sum()
    )
    frame["lag_30"] = frame.groupby("medicine_id")["quantity"].transform(
        lambda values: values.shift(1).rolling(30, min_periods=1).sum()
    )
    frame["rolling_7"] = frame.groupby("medicine_id")["quantity"].transform(
        lambda values: values.shift(1).rolling(7, min_periods=1).mean()
    )
    frame["day_of_week"] = frame["date"].dt.day_of_week
    frame["month"] = frame["date"].dt.month
    frame["trend"] = frame.groupby("medicine_id")["quantity"].transform(
        lambda values: values.shift(1).rolling(7, min_periods=2).mean()
        - values.shift(1).rolling(30, min_periods=2).mean()
    )
    return frame.fillna(0)
