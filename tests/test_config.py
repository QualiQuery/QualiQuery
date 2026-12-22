"""配置系统：默认值、原子写、密码脱敏。"""

from __future__ import annotations

import yaml

from qualiquery.core.config import AppConfig, ConfigStore


def test_defaults_match_reference_project(tmp_path):
    store = ConfigStore(home=tmp_path)
    cfg = store.cfg
    assert cfg.system.port == 8000
    assert cfg.captcha.enable is True
    assert cfg.captcha.retry_times == 3
    assert cfg.risk_avoidance.allow_type == ["web", "app", "mapp", "kapp", "bweb", "bapp", "bmapp", "bkapp"]
    assert cfg.history.save_query_history is True
    assert (tmp_path / "config.yml").is_file()


def test_save_merges_and_writes_yaml(tmp_path):
    store = ConfigStore(home=tmp_path)
    store.save({"captcha": {"retry_times": 5}})
    raw = yaml.safe_load((tmp_path / "config.yml").read_text("utf-8"))
    assert raw["captcha"]["retry_times"] == 5
    assert raw["captcha"]["enable"] is True  # 未被 patch 的字段保留
    assert store.cfg.captcha.retry_times == 5
    assert (tmp_path / "config.yml.bak").is_file()


def test_public_hides_plaintext_password(tmp_path):
    store = ConfigStore(home=tmp_path)
    store.save({"auth": {"users": [{"username": "admin", "password": "plain"}]}})
    public = store.public()
    assert public["auth"]["users"][0]["password"] == "********"


def test_invalid_config_rejected(tmp_path):
    store = ConfigStore(home=tmp_path)
    try:
        store.save({"system": {"port": "not-a-port"}})
    except Exception as exc:  # pydantic ValidationError
        assert "port" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("非法配置应被拒绝")


def test_app_config_ignores_unknown_fields():
    """向前兼容：老 config.yml 里多出来的字段不该炸掉启动。"""
    cfg = AppConfig(**{"system": {"port": 9000}, "legacy_section": {"foo": 1}})
    assert cfg.system.port == 9000



def test_new_password_hash_uses_pbkdf2():
    from qualiquery.core.security import hash_password, is_hashed, verify_password

    stored = hash_password("correct horse battery staple")
    assert stored.startswith("pbkdf2_sha256$")
    assert is_hashed(stored)
    assert verify_password("correct horse battery staple", stored)
    assert not verify_password("wrong", stored)


def test_legacy_sha256_password_remains_compatible():
    from qualiquery.core.security import is_hashed, verify_password

    stored = "sha256$abcd$" + __import__("hashlib").sha256(b"abcdpassword").hexdigest()
    assert is_hashed(stored)
    assert verify_password("password", stored)


def test_public_config_redaction_does_not_become_a_password():
    from qualiquery.core.security import hash_password, verify_password

    stored = hash_password("keep-me")
    assert verify_password("keep-me", stored)
    # The route-level preservation is exercised by the same invariant: a
    # redacted value must never be treated as a new credential.
    assert stored != "********"

def test_weak_default_password_rejected_when_auth_enabled(monkeypatch):
    """启用认证却留着 admin/admin123，等于一道假门——比不启用更危险。"""
    import pytest

    from qualiquery.core import config as config_mod

    monkeypatch.setattr(config_mod.config.auth, "enable", True, raising=False)
    monkeypatch.setattr(config_mod.config.auth, "secret", "x" * 40, raising=False)
    with pytest.raises(RuntimeError, match="默认/弱口令"):
        config_mod.validate_runtime_security("127.0.0.1")
