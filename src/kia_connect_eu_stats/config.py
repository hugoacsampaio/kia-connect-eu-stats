"""Where private data lives and how settings are read.

Order of precedence for every setting: environment variable > <data dir>/config.env > default.
The data dir is chosen by --data-dir, then KIA_DATA_DIR, then the platform default.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values

APP = "kia-connect-eu-stats"
CONFIG_FILE = "config.env"
AUTH_METHODS = ("auto", "op", "keychain", "env", "prompt")


def default_data_dir() -> Path:
    home = Path.home()
    if sys.platform == "darwin":
        return home / "Library" / "Application Support" / APP
    if os.name == "nt":
        return Path(os.environ.get("APPDATA", home)) / APP
    return Path(os.environ.get("XDG_DATA_HOME", home / ".local" / "share")) / APP


def resolve_data_dir(cli_value: str | os.PathLike | None = None) -> Path:
    raw = cli_value or os.environ.get("KIA_DATA_DIR")
    return Path(raw).expanduser().resolve() if raw else default_data_dir()


def ensure_private_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    try:
        path.chmod(0o700)
    except OSError:
        pass
    return path


@dataclass
class Config:
    data_dir: Path
    username: str | None = None
    region: int = 1
    auth: str = "auto"
    op_ref: str | None = None
    api_token: str | None = None
    cache_seconds: int = 300
    force_min_minutes: int = 30
    log_level: str = "INFO"

    @property
    def history_dir(self) -> Path:
        return self.data_dir / "history"

    @property
    def log_dir(self) -> Path:
        return self.data_dir / "logs"

    @property
    def state_file(self) -> Path:
        return self.data_dir / "state.json"

    @property
    def config_file(self) -> Path:
        return self.data_dir / CONFIG_FILE


def _int(value, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def load_config(data_dir: str | os.PathLike | None = None) -> Config:
    directory = resolve_data_dir(data_dir)
    file_values = dotenv_values(directory / CONFIG_FILE) if (directory / CONFIG_FILE).exists() else {}

    def get(name, default=None):
        return os.environ.get(name) or file_values.get(name) or default

    auth = (get("KIA_AUTH", "auto") or "auto").lower()
    if auth not in AUTH_METHODS:
        raise ValueError(f"KIA_AUTH must be one of {', '.join(AUTH_METHODS)}, not {auth!r}")
    return Config(
        data_dir=directory,
        username=get("KIA_USERNAME"),
        region=_int(get("KIA_REGION"), 1),
        auth=auth,
        op_ref=get("KIA_OP_REF"),
        api_token=get("KIA_API_TOKEN"),
        cache_seconds=_int(get("KIA_CACHE_SECONDS"), 300),
        force_min_minutes=_int(get("KIA_FORCE_MIN_MINUTES"), 30),
        log_level=(get("KIA_LOG_LEVEL", "INFO") or "INFO").upper(),
    )


def write_config(cfg: Config, values: dict[str, str]) -> Path:
    """Write config.env (mode 600). Only non-secret settings belong here."""
    ensure_private_dir(cfg.data_dir)
    lines = [f'{k}="{v}"' if " " in str(v) else f"{k}={v}" for k, v in values.items() if v not in (None, "")]
    cfg.config_file.write_text("\n".join(lines) + "\n")
    cfg.config_file.chmod(0o600)
    return cfg.config_file
