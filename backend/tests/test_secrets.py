"""The file secret store used on a headless Linux hub (SHC_SECRET_STORE=file)."""

from __future__ import annotations

import sys

import pytest

from app.core.config import Settings
from app.core.secrets import FileSecretStore, KeyringSecretStore, secret_store_from_settings
from app.providers.ewelink_lan.provider import EwelinkLanProvider


def test_round_trip_and_delete(tmp_path) -> None:
    path = tmp_path / "data" / "secrets.json"
    store = FileSecretStore(path)
    assert store.get("a") is None
    store.set("a", "1")
    store.set("b", "δύο")
    assert FileSecretStore(path).get("a") == "1"
    assert FileSecretStore(path).get("b") == "δύο"
    store.delete("a")
    store.delete("missing")
    assert store.get("a") is None and store.get("b") == "δύο"
    assert [f.name for f in path.parent.iterdir()] == ["secrets.json"]  # no temp file left


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permissions")
def test_file_is_owner_only(tmp_path) -> None:
    path = tmp_path / "secrets.json"
    store = FileSecretStore(path)
    store.set("a", "1")
    assert path.stat().st_mode & 0o777 == 0o600
    path.chmod(0o644)
    store.set("a", "2")
    assert path.stat().st_mode & 0o777 == 0o600


def test_damaged_file_is_not_overwritten(tmp_path) -> None:
    path = tmp_path / "secrets.json"
    path.write_text("{broken", encoding="utf-8")
    store = FileSecretStore(path)
    assert store.get("a") is None
    with pytest.raises(ValueError):
        store.set("a", "1")
    assert path.read_text(encoding="utf-8") == "{broken"


def test_setting_selects_the_store(tmp_path) -> None:
    assert isinstance(secret_store_from_settings(Settings(_env_file=None, data_dir=tmp_path)), KeyringSecretStore)
    settings = Settings(_env_file=None, data_dir=tmp_path, secret_store="file")
    secret_store_from_settings(settings).set("ewelink:1000abcdef", "devicekey")
    assert settings.secrets_path.is_file()
    # The Sonoff provider reads its device keys from the same store.
    assert EwelinkLanProvider(settings)._keystore.get_devicekey("1000abcdef") == "devicekey"
