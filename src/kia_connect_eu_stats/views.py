"""Turn a library Vehicle into plain dicts: key stats, every value, or an energy summary."""

from __future__ import annotations

import dataclasses
import datetime as dt

FIELDS = [
    ("battery_pct", "ev_battery_percentage"),
    ("range_km", "ev_driving_range"),
    ("charging", "ev_battery_is_charging"),
    ("plugged_in", "ev_battery_is_plugged_in"),
    ("charging_power_kw", "ev_charging_power"),
    ("charge_limit_ac_pct", "ev_charge_limits_ac"),
    ("charge_limit_dc_pct", "ev_charge_limits_dc"),
    ("battery_health_pct", "ev_battery_soh_percentage"),
    ("aux_12v_pct", "car_battery_percentage"),
    ("locked", "is_locked"),
    ("climate_on", "air_control_is_on"),
    ("odometer_km", "odometer"),
    ("latitude", "location_latitude"),
    ("longitude", "location_longitude"),
    ("last_updated", "last_updated_at"),
]

PRIVATE = {"id", "VIN", "key", "data", "mqtt_vehicle_id", "hu_client_id"}

KJ_PER_KWH = 3600          # the car reports battery energy in kJ
CHARGE_LOSS = 0.12         # assumed AC charging loss, grid -> battery
SOCKET_KW = 2.3            # home socket (granny cable), 10 A x 230 V
WINDOW_DAYS = 30


def _plain(value):
    return value.isoformat() if hasattr(value, "isoformat") else value


def _range_missing(range_km, battery_pct) -> bool:
    # After a remote wake some cars report range 0 with a non-empty battery.
    return range_km == 0 and (battery_pct or 0) > 0


def status(vehicle) -> dict:
    out = {"name": vehicle.name, "model": vehicle.model}
    for key, attr in FIELDS:
        out[key] = _plain(getattr(vehicle, attr, None))
    if _range_missing(out["range_km"], out["battery_pct"]):
        out["range_km"] = None
    return out


def everything(vehicle) -> dict:
    """Every non-empty value the library parsed, minus identifiers and raw data."""
    out = {}
    for f in dataclasses.fields(vehicle):
        name = f.name.lstrip("_")
        if name in PRIVATE or name.endswith(("_value", "_unit")) or name in out:
            continue
        value = getattr(vehicle, name, None)
        if value is None or value == [] or value == {}:
            continue
        if dataclasses.is_dataclass(value):
            value = dataclasses.asdict(value)
        elif isinstance(value, list):
            value = [dataclasses.asdict(v) if dataclasses.is_dataclass(v) else v for v in value]
        out[name] = _plain(value)
    return out


def _kwh(value, divisor=1000):
    return None if value is None else round(value / divisor, 1)


def summary(vehicle, today: dt.date | None = None) -> dict:
    """Energy view in kWh: battery now, and driving over the last 30 days."""
    out = {"name": vehicle.name, "model": vehicle.model}
    cap = getattr(vehicle, "ev_battery_capacity", None)
    rem = getattr(vehicle, "ev_battery_remain", None)
    out["battery_pct"] = getattr(vehicle, "ev_battery_percentage", None)
    out["battery_capacity_kwh"] = _kwh(cap, KJ_PER_KWH)
    out["battery_left_kwh"] = _kwh(rem, KJ_PER_KWH)
    out["battery_left_pct_of_capacity"] = round(100 * rem / cap, 1) if cap and rem else None
    out["range_km"] = getattr(vehicle, "ev_driving_range", None)
    out["range_at_ac_limit_km"] = getattr(vehicle, "ev_target_range_charge_AC", None)
    out["battery_temp_c"] = getattr(vehicle, "ev_battery_temperature_max", None)
    out["avg_kwh_per_100km_car"] = getattr(vehicle, "average_fuel_economy_accumulated", None)
    for key, attr in (("to_full_dc_fast_h", "ev_estimated_fast_charge_duration"),
                      ("to_full_wallbox_h", "ev_estimated_station_charge_duration"),
                      ("to_full_home_socket_h", "ev_estimated_portable_charge_duration")):
        minutes = getattr(vehicle, attr, None)
        out[key] = round(minutes / 60, 1) if minutes else None

    since = (today or dt.date.today()) - dt.timedelta(days=WINDOW_DAYS)
    days = [d for d in (getattr(vehicle, "daily_stats", None) or [])
            if d.date and d.date.date() >= since]
    total = sum(d.total_consumed or 0 for d in days)
    dist = sum(d.distance or 0 for d in days)
    out["window_days"] = WINDOW_DAYS
    out["days_driven"] = len(days)
    out["distance_km"] = round(dist, 1)
    out["used_kwh"] = _kwh(total)
    out["used_kwh_per_100km"] = round(total / 10 / dist, 1) if dist else None
    for key, field in (("drive_kwh", "engine_consumption"),
                       ("climate_kwh", "climate_consumption"),
                       ("electronics_kwh", "onboard_electronics_consumption"),
                       ("battery_care_kwh", "battery_care_consumption"),
                       ("regenerated_kwh", "regenerated_energy")):
        out[key] = _kwh(sum(getattr(d, field, 0) or 0 for d in days))
    grid = total / 1000 / (1 - CHARGE_LOSS)
    out["grid_kwh_est"] = round(grid, 1)
    out["grid_kwh_per_day_est"] = round(grid / WINDOW_DAYS, 1)
    out["home_socket_h_per_day"] = round(grid / WINDOW_DAYS / SOCKET_KW, 1)
    biggest = max(days, key=lambda d: d.total_consumed or 0, default=None)
    if biggest:
        b_kwh = (biggest.total_consumed or 0) / 1000 / (1 - CHARGE_LOSS)
        out["biggest_day"] = {
            "date": biggest.date.strftime("%Y-%m-%d"),
            "distance_km": round(biggest.distance or 0, 1),
            "used_kwh": _kwh(biggest.total_consumed),
            "home_socket_h": round(b_kwh / SOCKET_KW, 1),
        }
    return out


def daily_rows(vehicle) -> dict[str, dict]:
    rows = {}
    for d in getattr(vehicle, "daily_stats", None) or []:
        if not d.date:
            continue
        rows[d.date.strftime("%Y-%m-%d")] = {
            "distance_km": round(d.distance or 0, 1),
            "used_wh": d.total_consumed,
            "drive_wh": d.engine_consumption,
            "climate_wh": d.climate_consumption,
            "electronics_wh": d.onboard_electronics_consumption,
            "battery_care_wh": d.battery_care_consumption,
            "regenerated_wh": d.regenerated_energy,
        }
    return rows
