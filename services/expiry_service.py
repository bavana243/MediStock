from datetime import date, timedelta

from models.database import Batch


def expiry_batches(days, include_expired=False):
    today = date.today()
    end = today + timedelta(days=days)
    query = Batch.query.filter(Batch.available_quantity > 0)
    if include_expired:
        query = query.filter(Batch.expiry_date < today)
    else:
        query = query.filter(Batch.expiry_date >= today, Batch.expiry_date <= end)
    return query.order_by(Batch.expiry_date).all()


def expiry_risk(batch, daily_sales_rate):
    remaining = (batch.expiry_date - date.today()).days
    if remaining < 0:
        return "Expired", batch.available_quantity

    expected_sales = int(daily_sales_rate * max(remaining, 0))
    estimated_unsold = max(batch.available_quantity - expected_sales, 0)
    if remaining <= 30 and estimated_unsold > 0:
        return "High", estimated_unsold
    if remaining <= 60 and estimated_unsold > 0:
        return "Medium", estimated_unsold
    return "Low", estimated_unsold
