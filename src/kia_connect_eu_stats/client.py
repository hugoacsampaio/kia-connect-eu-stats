"""KiaStats: the library entry point other apps use.

    from kia_connect_eu_stats import KiaStats
    kia = KiaStats()                 # reads config from the data dir
    print(kia.status())              # list of dicts, one per car

Every read uses Kia's cloud cache and does not wake the car, except force_refresh().
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import threading
import time
from typing import Callable

from . import auth, history, views
from .config import Config, ensure_private_dir, load_config

log = logging.getLogger(__name__)

BRAND_KIA = 1
SUPPORTED_REGIONS = (1, 9)  # 1 = Europe, 9 = Europe CCI/GSPA


class KiaError(RuntimeError):
    pass


class OtpRequired(KiaError):
    pass


class ForceTooSoon(KiaError):
    pass


OtpPrompt = Callable[[object], tuple[str, str]]  # (otp_request) -> ("EMAIL"|"SMS", code)


class KiaStats:
    def __init__(self, config: Config | None = None, data_dir=None,
                 interactive: bool = False, otp_prompt: OtpPrompt | None = None):
        self.cfg = config or load_config(data_dir)
        self.interactive = interactive
        self.otp_prompt = otp_prompt
        self._vm = None
        self._last_read = 0.0
        self._lock = threading.RLock()

    # ---- connection -------------------------------------------------------------
    def _connect(self):
        from hyundai_kia_connect_api import VehicleManager

        cfg = self.cfg
        if not cfg.username:
            raise KiaError("KIA_USERNAME is not set. Run `kia-stats init`.")
        if cfg.region not in SUPPORTED_REGIONS:
            raise KiaError(f"KIA_REGION must be 1 or 9, not {cfg.region}.")
        password = auth.get_password(cfg, self.interactive)
        vm = VehicleManager(region=cfg.region, brand=BRAND_KIA, username=cfg.username,
                            password=password, pin="", token=auth.load_token(password),
                            language="en")
        if vm.token is None:
            self._login(vm)
        else:
            try:
                vm.check_and_refresh_token()
            except Exception as exc:  # noqa: BLE001 - library raises many types
                log.info("cached login failed (%s); logging in again", exc)
                auth.forget_token()
                vm.token = None
                self._login(vm)
            if not vm.vehicles:
                vm.initialize_vehicles()
        auth.save_token(vm.token)
        return vm

    def _login(self, vm) -> None:
        from hyundai_kia_connect_api.const import OTP_NOTIFY_TYPE

        result = vm.login()
        if result is True:
            return
        if result is False:
            raise KiaError("Login failed. Check KIA_USERNAME, KIA_REGION and the password.")
        if not self.otp_prompt:
            raise OtpRequired("Kia asks for a one-time code. Run `kia-stats status` in a terminal once.")
        channel, code = self.otp_prompt(result)
        vm.send_otp(OTP_NOTIFY_TYPE[channel])
        vm.verify_otp_and_complete_login(code)

    @property
    def vm(self):
        with self._lock:
            if self._vm is None:
                self._vm = self._connect()
            return self._vm

    # ---- reads ------------------------------------------------------------------
    def refresh(self, max_age: float | None = None) -> None:
        """Read the cloud cache unless the last read is younger than max_age seconds."""
        with self._lock:
            age = time.monotonic() - self._last_read
            if max_age is not None and self._last_read and age < max_age:
                return
            vm = self.vm
            vm.check_and_refresh_token()
            vm.update_all_vehicles_with_cached_state()
            auth.save_token(vm.token)
            self._last_read = time.monotonic()

    def force_refresh(self, override_interval: bool = False, attempts: int = 3, wait_s: int = 15) -> None:
        """Wake the car for fresh data. Guarded by KIA_FORCE_MIN_MINUTES."""
        with self._lock:
            self._check_force_interval(override_interval)
            vm = self.vm
            vm.force_refresh_all_vehicles_states()
            self._write_state(last_force=dt.datetime.now(dt.UTC).isoformat(timespec="seconds"))
            vm.update_all_vehicles_with_cached_state()
            for attempt in range(attempts):
                if not any(views._range_missing(getattr(v, "ev_driving_range", None),
                                                getattr(v, "ev_battery_percentage", None))
                           for v in vm.vehicles.values()):
                    break
                log.info("range not reported yet; re-reading in %ss (%s/%s)", wait_s, attempt + 1, attempts)
                time.sleep(wait_s)
                vm.update_all_vehicles_with_cached_state()
            auth.save_token(vm.token)
            self._last_read = time.monotonic()

    def vehicles(self) -> list:
        return list(self.vm.vehicles.values())

    def status(self, max_age: float | None = None) -> list[dict]:
        self.refresh(max_age)
        return [views.status(v) for v in self.vehicles()]

    def everything(self, max_age: float | None = None) -> list[dict]:
        self.refresh(max_age)
        return [views.everything(v) for v in self.vehicles()]

    def summary(self, max_age: float | None = None) -> list[dict]:
        self.refresh(max_age)
        return [views.summary(v) for v in self.vehicles()]

    # ---- history ----------------------------------------------------------------
    def log_snapshot(self) -> dict:
        """Read once, append a snapshot per car, merge daily stats. Returns counts."""
        self.refresh()
        days = 0
        for v in self.vehicles():
            snap = views.status(v)
            snap.update({k: val for k, val in views.summary(v).items() if k not in snap})
            history.append_snapshot(self.cfg.history_dir, snap)
            days = history.merge_daily(self.cfg.history_dir, views.daily_rows(v))
        return {"cars": len(self.vehicles()), "days_in_history": days}

    def daily_history(self, days: int | None = None) -> dict:
        return history.read_daily(self.cfg.history_dir, days)

    def snapshots(self, limit: int | None = None) -> list[dict]:
        return history.read_snapshots(self.cfg.history_dir, limit)

    # ---- state ------------------------------------------------------------------
    def _read_state(self) -> dict:
        try:
            return json.loads(self.cfg.state_file.read_text())
        except (OSError, ValueError):
            return {}

    def _write_state(self, **values) -> None:
        ensure_private_dir(self.cfg.data_dir)
        state = self._read_state() | values
        self.cfg.state_file.write_text(json.dumps(state))

    def _check_force_interval(self, override: bool) -> None:
        last = self._read_state().get("last_force")
        if not last or override:
            return
        elapsed = dt.datetime.now(dt.UTC) - dt.datetime.fromisoformat(last)
        wait = dt.timedelta(minutes=self.cfg.force_min_minutes) - elapsed
        if wait.total_seconds() > 0:
            raise ForceTooSoon(
                f"Last wake-up was {int(elapsed.total_seconds() // 60)} min ago. Waking the car "
                f"drains its 12V battery; wait {int(wait.total_seconds() // 60) + 1} min, or override.")
