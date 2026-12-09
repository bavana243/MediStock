from datetime import date, timedelta

from services.expiry_service import expiry_risk


class DemoBatch:
    expiry_date = date.today() + timedelta(days=20)
    available_quantity = 100


def test_expiry_risk_high_when_soon_expiring():
    risk, unsold = expiry_risk(DemoBatch(), 1)
    assert risk == "High"
    assert unsold == 80
