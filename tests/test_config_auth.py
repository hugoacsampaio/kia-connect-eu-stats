import json
import stat

import pytest

from kia_connect_eu_stats import auth
from kia_connect_eu_stats.config import load_config, resolve_data_dir, write_config


def test_data_dir_precedence(tmp_path, monkeypatch):
    monkeypatch.setenv("KIA_DATA_DIR", str(tmp_path / "from-env"))
    assert resolve_data_dir() == (tmp_path / "from-env").resolve()
    assert resolve_data_dir(tmp_path / "from-cli") == (tmp_path / "from-cli").resolve()


def test_env_overrides_config_file(data_dir, monkeypatch):
    monkeypatch.setenv("KIA_REGION", "9")
    cfg = load_config(data_dir)
    assert cfg.username == "driver@example.invalid"
    assert cfg.region == 9
    assert cfg.history_dir == data_dir / "history"


def test_bad_auth_method(data_dir, monkeypatch):
    monkeypatch.setenv("KIA_AUTH", "magic")
    with pytest.raises(ValueError):
        load_config(data_dir)


def test_write_config_is_private(tmp_path):
    cfg = load_config(tmp_path / "new")
    path = write_config(cfg, {"KIA_USERNAME": "a@example.invalid", "KIA_OP_REF": "op://v/i/password"})
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(cfg.data_dir.stat().st_mode) == 0o700


def test_password_from_env(data_dir, memkeyring):
    cfg = load_config(data_dir)
    assert auth.get_password(cfg, interactive=False) == "not-a-real-password"


def test_auto_prefers_op_then_keychain(data_dir, memkeyring, monkeypatch):
    monkeypatch.setenv("KIA_AUTH", "auto")
    cfg = load_config(data_dir)
    assert auth.resolve_method(cfg) == "env"
    memkeyring.set_password(auth.SERVICE, cfg.username, "pw")
    assert auth.resolve_method(cfg) == "keychain"
    monkeypatch.setenv("KIA_OP_REF", "op://v/i/password")
    assert auth.resolve_method(load_config(data_dir)) == "op"


def test_prompt_refuses_non_interactive(data_dir, memkeyring, monkeypatch):
    monkeypatch.setenv("KIA_AUTH", "prompt")
    with pytest.raises(auth.AuthError):
        auth.get_password(load_config(data_dir), interactive=False)


def test_token_cached_without_password(memkeyring):
    from hyundai_kia_connect_api.Token import Token
    auth.save_token(Token(username="u", password="secret", access_token="a"))
    stored = json.loads(memkeyring.store[(auth.SERVICE, auth.TOKEN_KEY)])
    assert stored["password"] == ""
    assert auth.load_token("secret").password == "secret"


def test_legacy_keychain_entries_move(memkeyring, monkeypatch):
    monkeypatch.setattr(auth, "LEGACY_SERVICES", ("old-name",))
    memkeyring.set_password("old-name", auth.OP_SA_KEY, "sa-token")
    assert auth.kc_get(auth.OP_SA_KEY) == "sa-token"
    assert ("old-name", auth.OP_SA_KEY) not in memkeyring.store
    assert (auth.SERVICE, auth.OP_SA_KEY) in memkeyring.store


def test_logout_clears_everything(memkeyring, monkeypatch):
    monkeypatch.setattr(auth, "LEGACY_SERVICES", ("old-name",))
    for svc in (auth.SERVICE, "old-name"):
        for key in ("u", auth.TOKEN_KEY, auth.OP_SA_KEY):
            memkeyring.set_password(svc, key, "x")
    auth.logout("u")
    assert memkeyring.store == {}
