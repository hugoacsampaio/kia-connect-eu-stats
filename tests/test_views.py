import datetime as dt

from kia_connect_eu_stats import views

from .conftest import fake_vehicle


def test_status_basic():
    s = views.status(fake_vehicle())
    assert s["battery_pct"] == 50
    assert s["range_km"] == 250.0
    assert s["locked"] is True


def test_status_hides_zero_range_with_charge():
    v = fake_vehicle()
    v.ev_driving_range = (0.0, 1)
    assert views.status(v)["range_km"] is None
    v.ev_battery_percentage = 0
    assert views.status(v)["range_km"] == 0.0


def test_everything_drops_identifiers():
    out = views.everything(fake_vehicle())
    assert "VIN" not in out and "id" not in out and "key" not in out
    assert out["ev_battery_percentage"] == 50
    assert isinstance(out["daily_stats"][0], dict)


def test_summary_kwh_and_window():
    s = views.summary(fake_vehicle(), today=dt.date(2030, 1, 31))
    assert s["battery_capacity_kwh"] == 60.0
    assert s["battery_left_kwh"] == 30.0
    assert s["days_driven"] == 2          # 2029-12-01 is outside 30 days
    assert s["distance_km"] == 100.0
    assert s["used_kwh"] == 15.0
    assert s["used_kwh_per_100km"] == 15.0
    assert s["to_full_home_socket_h"] == 10.0
    assert s["biggest_day"]["date"] == "2030-01-30"


def test_daily_rows():
    rows = views.daily_rows(fake_vehicle())
    assert rows["2030-01-30"]["used_wh"] == 10000
