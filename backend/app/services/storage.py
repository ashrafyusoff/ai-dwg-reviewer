"""Pluggable file storage abstraction (Stage 1 local disk; Stage 2/3 Blob/NAS/S3 ready)."""
from __future__ import annotations

import os
from abc import ABC, abstractmethod
from pathlib import Path

from .. import config


class StorageBackend(ABC):
    @abstractmethod
    def write_bytes(self, rel_path: str, data: bytes) -> str: ...

    @abstractmethod
    def read_bytes(self, rel_path: str) -> bytes: ...

    @abstractmethod
    def exists(self, rel_path: str) -> bool: ...

    @abstractmethod
    def delete_file(self, rel_path: str) -> bool: ...


class LocalStorageBackend(StorageBackend):
    """Stage 1 local filesystem storage under ``application_data/``."""

    def resolve(self, rel_path: str) -> Path:
        return config.from_relative(rel_path)

    def write_bytes(self, rel_path: str, data: bytes) -> str:
        target = self.resolve(rel_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return config.to_relative(target)

    def read_bytes(self, rel_path: str) -> bytes:
        return self.resolve(rel_path).read_bytes()

    def exists(self, rel_path: str) -> bool:
        if not rel_path:
            return False
        return self.resolve(rel_path).exists()

    def delete_file(self, rel_path: str) -> bool:
        if not rel_path:
            return False
        target = self.resolve(rel_path)
        try:
            if target.exists() and target.is_file():
                target.unlink()
                return True
        except OSError:
            pass
        return False


def get_storage() -> StorageBackend:
    """Return the configured storage backend.

    Stage 1 (default): ``local`` (``LocalStorageBackend``).
    Stage 2/3 extension points via ``MDR_STORAGE_BACKEND``:
    - ``azure_blob``: Azure Blob Storage (configure ``AZURE_STORAGE_CONNECTION_STRING`` & container).
    - ``s3`` / ``minio``: S3-compatible object storage (configure ``S3_ENDPOINT_URL`` & bucket).
    - ``nas``: Mounted SMB/NFS share (works directly with ``LocalStorageBackend`` via ``MDR_DATA_DIR``).
    """
    backend = os.getenv("MDR_STORAGE_BACKEND", "local").strip().lower()
    if backend in ("local", "nas", ""):
        return LocalStorageBackend()
    raise NotImplementedError(
        f"Storage backend '{backend}' requires cloud SDK configuration. See docs/DEPLOYMENT_STAGES.md."
    )
