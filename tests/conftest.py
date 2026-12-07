"""Shared fixtures. All car data here is invented; none comes from a real car."""

import datetime as dt

import keyring
import pytest
from keyring.backend import KeyringBackend
from keyring.errors import PasswordDeleteError


class MemoryKeyring(KeyringBackend):
    priority = 1

    def __init__(self):
        self.store = {}

    def get_password(self, service, username):
        return self.store.get((service, username))

    def set_password(self, service, username, password):
        self.store[(service, username)] = password

    def delete_password(self, service, username):
        if (service, username) not in self.store:
            raise PasswordDeleteError()
        del self.store[(service, username)]


@pytest.fixture
def memkeyring():
    previous = keyring.get_keyring()
    ring = MemoryKeyring()
    keyring.set_keyring(ring)
    yield ring
    keyring.set_keyring(previous)


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.delenv("KIA_DATA_DIR", raising=False)
    for name in ("KIA_USERNAME", "KIA_REGION", "KIA_AUTH", "KIA_OP_REF", "KIA_PASSWORD", "KIA_API_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    d = tmp_path / "private"
    d.mkdir()
    (d / "config.env").write_text("KIA_USERNAME=driver@example.invalid\nKIA_REGION=1\nKIA_AUTH=env\n")
    monkeypatch.setenv("KIA_PASSWORD", "not-a-real-password")
    return d


def fake_vehicle(today=dt.date(2030, 1, 31)):
    from hyundai_kia_connect_api import Vehicle
    from hyundai_kia_connect_api.Vehicle import DailyDrivingStats

    v = Vehicle(id="test-id", name="TestCar", model="TestModel", VIN="TEST-VIN")
    v.ev_battery_percentage = 50
    v.ev_battery_capacity = 216000      # 60 kWh in kJ
    v.ev_battery_remain = 108000        # 30 kWh
    v.ev_driving_range = (250.0, 1)
    v.odometer = (1000.0, 1)
    v.is_locked = True
    v.ev_estimated_portable_charge_duration = (600, 1)
    v.daily_stats = [
        DailyDrivingStats(date=dt.datetime(2030, 1, 30), total_consumed=10000, engine_consumption=9000,
                          climate_consumption=500, onboard_electronics_consumption=400,
                          battery_care_consumption=100, regenerated_energy=2000, distance=60.0, distance_unit="km"),
        DailyDrivingStats(date=dt.datetime(2030, 1, 10), total_consumed=5000, engine_consumption=4500,
                          climate_consumption=250, onboard_electronics_consumption=200,
                          battery_care_consumption=50, regenerated_energy=1000, distance=40.0, distance_unit="km"),
        DailyDrivingStats(date=dt.datetime(2029, 12, 1), total_consumed=99999, engine_consumption=0,
                          climate_consumption=0, onboard_electronics_consumption=0,
                          battery_care_consumption=0, regenerated_energy=0, distance=999.0, distance_unit="km"),
    ]
    return v
