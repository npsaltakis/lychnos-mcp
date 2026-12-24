"""Local storage of eWeLink device data obtained once from the eWeLink Open API.

- devicekey (secret)        -> the secret store: OS keyring, or a file on a headless hub
                               (app/core/secrets.py)
- uiid / model / name       -> ``<data_dir>/ewelink_devices.json`` (not secret)
"""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel

from app.core.secrets import KeyringSecretStore, SecretStore


class EwelinkDeviceInfo(BaseModel):
    deviceid: str
    name: str
    uiid: int | None = None
    model: str | None = None
    brand: str | None = None


class KeyStore:
    def __init__(self, data_dir: Path, secrets: SecretStore | None = None) -> None:
        self._secrets = secrets or KeyringSecretStore()
        self._path = data_dir / "ewelink_devices.json"

    # ---- metadata
    def load(self) -> dict[str, EwelinkDeviceInfo]:
        if not self._path.exists():
            return {}
        raw = json.loads(self._path.read_text(encoding="utf-8"))
        return {d["deviceid"]: EwelinkDeviceInfo.model_validate(d) for d in raw}

    def save(self, devices: list[EwelinkDeviceInfo]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(
            json.dumps([d.model_dump() for d in devices], indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    # ---- secrets
    def get_devicekey(self, deviceid: str) -> str | None:
        return self._secrets.get(f"ewelink:{deviceid}")

    def set_devicekey(self, deviceid: str, devicekey: str) -> None:
        self._secrets.set(f"ewelink:{deviceid}", devicekey)
