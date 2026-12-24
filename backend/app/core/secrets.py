"""Small secrets store for integration credentials (Telegram token, SMTP password, Web Push key…).

Production: the OS keyring (Windows Credential Manager, GNOME Keyring/KWallet, macOS Keychain),
like the eWeLink device keys. A headless Linux hub has no unlocked keyring, so there
``SHC_SECRET_STORE=file`` keeps them in ``<data_dir>/secrets.json`` (owner-only, not encrypted).
Tests use ``MemorySecretStore`` so they never touch the real keyring.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from app.core.config import Settings

log = logging.getLogger(__name__)

SERVICE = "SmartHomeControl"


class SecretStore(Protocol):
    def get(self, name: str) -> str | None: ...
    def set(self, name: str, value: str) -> None: ...
    def delete(self, name: str) -> None: ...


class KeyringSecretStore:
    def get(self, name: str) -> str | None:
        import keyring
        from keyring.errors import KeyringError

        try:
            return keyring.get_password(SERVICE, name)
        except KeyringError:
            log.exception("keyring read failed", extra={"ctx": {"name": name}})
            return None

    def set(self, name: str, value: str) -> None:
        import keyring

        keyring.set_password(SERVICE, name, value)

    def delete(self, name: str) -> None:
        import keyring
        from keyring.errors import PasswordDeleteError

        try:
            keyring.delete_password(SERVICE, name)
        except PasswordDeleteError:
            pass


class FileSecretStore:
    """Plain JSON file readable only by its owner. Read on every call, so keys stored by a setup command count at once."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def _load(self) -> dict[str, str]:
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        if not isinstance(raw, dict):
            raise ValueError(f"{self._path} is not a JSON object")
        return raw

    def _save(self, values: dict[str, str]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_name(self._path.name + ".tmp")
        tmp.unlink(missing_ok=True)
        # Created owner-only, then swapped in: never readable by others, never half-written.
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(values, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self._path)

    def get(self, name: str) -> str | None:
        try:
            return self._load().get(name)
        except (OSError, ValueError):
            log.exception("secrets file read failed", extra={"ctx": {"name": name}})
            return None

    # set/delete let a damaged file raise instead of replacing the other secrets with an empty file.
    def set(self, name: str, value: str) -> None:
        self._save({**self._load(), name: value})

    def delete(self, name: str) -> None:
        values = self._load()
        if values.pop(name, None) is not None:
            self._save(values)


def secret_store_from_settings(settings: Settings) -> SecretStore:
    if settings.secret_store == "file":
        return FileSecretStore(settings.secrets_path)
    return KeyringSecretStore()


class MemorySecretStore:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    def get(self, name: str) -> str | None:
        return self.values.get(name)

    def set(self, name: str, value: str) -> None:
        self.values[name] = value

    def delete(self, name: str) -> None:
        self.values.pop(name, None)
