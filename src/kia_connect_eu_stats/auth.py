"""Where the Kia password comes from, and where the login token is cached.

Password sources (KIA_AUTH):
  op        1Password CLI: `op read $KIA_OP_REF`. Uses a service account token from the
            keychain if one is stored (no Touch ID), else the 1Password desktop app.
  keychain  system keychain (macOS Keychain, Windows Credential Locker, Secret Service).
  env       KIA_PASSWORD environment variable. For containers and CI; never put it in a file.
  prompt    ask on the terminal every login.
  auto      op if KIA_OP_REF is set, else keychain if a password is stored, else env, else prompt.

The Kia login token is cached in the keychain without the password. If no keychain is
available, the token lives in memory only and every run logs in again.
"""

from __future__ import annotations

import getpass
import json
import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path

import keyring
from keyring.errors import KeyringError, PasswordDeleteError

from .config import APP, Config

log = logging.getLogger(__name__)

SERVICE = APP
# Older keychain service names to move entries from on first read (comma-separated, optional).
LEGACY_SERVICES = tuple(s for s in os.environ.get("KIA_KEYCHAIN_LEGACY", "").split(",") if s)
TOKEN_KEY = "token"
OP_SA_KEY = "op-service-account"


class AuthError(RuntimeError):
    pass


def keychain_available() -> bool:
    try:
        backend = keyring.get_keyring()
    except Exception:  # noqa: BLE001
        return False
    return "fail" not in type(backend).__module__ and "null" not in type(backend).__module__


def kc_get(key: str) -> str | None:
    if not keychain_available():
        return None
    try:
        value = keyring.get_password(SERVICE, key)
        if value is not None:
            return value
        for old in LEGACY_SERVICES:
            value = keyring.get_password(old, key)
            if value is not None:
                keyring.set_password(SERVICE, key, value)
                kc_delete(key, old)
                log.info("moved keychain entry %r from %r to %r", key, old, SERVICE)
                return value
    except KeyringError as exc:
        log.warning("keychain read failed: %s", exc)
    return None


def kc_set(key: str, value: str) -> None:
    if not keychain_available():
        raise AuthError("No system keychain available on this machine.")
    keyring.set_password(SERVICE, key, value)


def kc_delete(key: str, service: str = SERVICE) -> None:
    try:
        keyring.delete_password(service, key)
    except (PasswordDeleteError, KeyringError):
        pass


def _find_op() -> str | None:
    return shutil.which("op") or next(
        (c for c in ("/opt/homebrew/bin/op", "/usr/local/bin/op") if Path(c).exists()), None)


def _from_op(cfg: Config) -> str:
    if not cfg.op_ref:
        raise AuthError("KIA_AUTH=op needs KIA_OP_REF (a 1Password secret reference).")
    op = _find_op()
    if not op:
        raise AuthError("1Password CLI `op` not found.")
    op_env = dict(os.environ)
    sa_token = kc_get(OP_SA_KEY)
    if sa_token:
        op_env["OP_SERVICE_ACCOUNT_TOKEN"] = sa_token
    result = subprocess.run([op, "read", cfg.op_ref], capture_output=True, text=True,
                            timeout=120, env=op_env)
    if result.returncode != 0:
        raise AuthError(f"1Password read failed: {result.stderr.strip()}")
    return result.stdout.strip()


def resolve_method(cfg: Config) -> str:
    if cfg.auth != "auto":
        return cfg.auth
    if cfg.op_ref:
        return "op"
    if cfg.username and kc_get(cfg.username):
        return "keychain"
    if os.environ.get("KIA_PASSWORD"):
        return "env"
    return "prompt"


def get_password(cfg: Config, interactive: bool) -> str:
    method = resolve_method(cfg)
    log.debug("password source: %s", method)
    if method == "op":
        return _from_op(cfg)
    if method == "keychain":
        value = kc_get(cfg.username or "")
        if not value:
            raise AuthError("No password in the keychain. Run: kia-stats auth set-password")
        return value
    if method == "env":
        value = os.environ.get("KIA_PASSWORD")
        if not value:
            raise AuthError("KIA_AUTH=env but KIA_PASSWORD is not set.")
        return value
    if method == "prompt":
        if not (interactive and sys.stdin.isatty()):
            raise AuthError("No password source for a non-interactive run. Set KIA_OP_REF, "
                            "store one with `kia-stats auth set-password`, or set KIA_PASSWORD.")
        return getpass.getpass(f"Kia Connect password for {cfg.username}: ")
    raise AuthError(f"Unknown auth method {method!r}")


def load_token(password: str):
    from hyundai_kia_connect_api.Token import Token
    raw = kc_get(TOKEN_KEY)
    if not raw:
        return None
    try:
        data = json.loads(raw)
        data["password"] = password
        return Token.from_dict(data)
    except (ValueError, KeyError):
        return None


def save_token(token) -> None:
    if token is None or not keychain_available():
        return
    data = token.to_dict()
    data["password"] = ""  # the library copies the password into the token; keep it out
    try:
        keyring.set_password(SERVICE, TOKEN_KEY, json.dumps(data, default=str))
    except KeyringError as exc:
        log.warning("could not cache login token: %s", exc)


def forget_token() -> None:
    kc_delete(TOKEN_KEY)


def logout(username: str | None) -> None:
    for service in (SERVICE, *LEGACY_SERVICES):
        for key in filter(None, (username, TOKEN_KEY, OP_SA_KEY)):
            kc_delete(key, service)
