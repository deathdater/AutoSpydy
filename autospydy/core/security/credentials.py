"""Secure credential reference manager using OS keyring with restricted local fallback."""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path

SERVICE_NAME = "AutoSpydy"


class CredentialManager:
    """Stores secrets by reference ID so credentials never appear in workflows or logs."""

    def __init__(self, fallback_path: Path | None = None) -> None:
        self._fallback_path = fallback_path
        self._keyring = None
        try:
            import keyring  # type: ignore

            self._keyring = keyring
        except Exception:
            self._keyring = None

    def set_secret(self, ref_id: str, secret: str) -> None:
        if self._keyring is not None:
            try:
                self._keyring.set_password(SERVICE_NAME, ref_id, secret)
                return
            except Exception:
                pass
        data = self._read_store()
        data[ref_id] = base64.b64encode(secret.encode("utf-8")).decode("ascii")
        self._write_store(data)

    def get_secret(self, ref_id: str) -> str | None:
        if self._keyring is not None:
            try:
                val = self._keyring.get_password(SERVICE_NAME, ref_id)
                if val is not None:
                    return val
            except Exception:
                pass
        encoded = self._read_store().get(ref_id)
        if not encoded:
            return None
        return base64.b64decode(encoded.encode("ascii")).decode("utf-8")

    def delete_secret(self, ref_id: str) -> None:
        if self._keyring is not None:
            try:
                self._keyring.delete_password(SERVICE_NAME, ref_id)
            except Exception:
                pass
        data = self._read_store()
        if ref_id in data:
            del data[ref_id]
            self._write_store(data)

    def _read_store(self) -> dict[str, str]:
        if not self._fallback_path or not self._fallback_path.exists():
            return {}
        try:
            return json.loads(self._fallback_path.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _write_store(self, data: dict[str, str]) -> None:
        if not self._fallback_path:
            return
        self._fallback_path.parent.mkdir(parents=True, exist_ok=True)
        self._fallback_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        try:
            os.chmod(self._fallback_path, 0o600)
        except OSError:
            pass
