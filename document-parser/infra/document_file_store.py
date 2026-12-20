"""Uploaded document files on the local disk — the `DocumentFileStore` port's adapter.

Every filesystem call the document use cases need lives here, so the services
above it only handle the `storage_path` strings a `Document` persists.
"""

from __future__ import annotations

import hashlib
import logging
import os
import shutil
from pathlib import Path
from typing import BinaryIO

from domain.access_context import require_current_scope, safe_org_segment

logger = logging.getLogger(__name__)

_WRITE_CHUNK_SIZE = 64 * 1024  # 64 KB chunks for streaming writes
_HASH_CHUNK_SIZE = 1024 * 1024  # 1 MB chunks when hashing a stored file


class LocalDocumentFileStore:
    """Adapter for the `DocumentFileStore` port, rooted at one upload directory."""

    def __init__(self, upload_dir: str) -> None:
        self._upload_dir = upload_dir

    def save(self, file_name: str, content: BinaryIO) -> str:
        org_id = require_current_scope().org_id
        if not file_name or file_name in (".", "..") or "/" in file_name or "\\" in file_name:
            raise ValueError(f"Not a valid upload file name: {file_name!r}")
        org_segment = safe_org_segment(org_id)
        upload_root = Path(self._upload_dir).resolve()
        org_root = (upload_root / org_segment).resolve()
        if not org_root.is_relative_to(upload_root) or org_root == upload_root:
            raise ValueError(f"Refused to save outside upload dir for org {org_id!r}")
        resolved_target = (org_root / file_name).resolve()
        if not resolved_target.is_relative_to(org_root) or resolved_target == org_root:
            raise ValueError(f"Refused to save outside org upload dir: {file_name!r}")

        org_dir = os.path.join(self._upload_dir, org_segment)
        file_path = os.path.join(org_dir, file_name)
        os.makedirs(org_dir, exist_ok=True)
        try:
            # Fixed-size chunks: the upload is never whole in memory.
            with open(file_path, "wb") as f:
                shutil.copyfileobj(content, f, _WRITE_CHUNK_SIZE)
        except BaseException:
            # No document will ever point at a half-written file.
            Path(file_path).unlink(missing_ok=True)
            raise
        return os.path.abspath(file_path)

    def discard(self, storage_path: str) -> None:
        os.unlink(storage_path)

    def delete(self, storage_path: str) -> None:
        org_id = require_current_scope().org_id
        # The path comes from the database: only ever delete inside the
        # tenant's upload directory (or the legacy flat upload directory for
        # `default`), after resolving symlinks and `..` segments.
        try:
            real_path = Path(storage_path).resolve()
            real_upload_dir = Path(self._upload_dir).resolve()
            real_org_dir = (real_upload_dir / safe_org_segment(org_id)).resolve()
            in_org_dir = (
                real_org_dir.is_relative_to(real_upload_dir)
                and real_path.is_relative_to(real_org_dir)
                and real_path != real_org_dir
            )
            in_legacy_default = org_id == "default" and real_path.parent == real_upload_dir
            if (in_org_dir or in_legacy_default) and real_path.exists():
                os.unlink(real_path)
            elif os.path.exists(storage_path):
                logger.warning("Refused to delete file outside upload dir: %s", storage_path)
        except FileNotFoundError:
            logger.info("File already removed: %s", storage_path)
        except PermissionError:
            logger.error("Permission denied deleting file: %s", storage_path)
        except OSError:
            logger.warning("Could not delete file: %s", storage_path, exc_info=True)

    def has_file(self, storage_path: str) -> bool:
        return Path(storage_path).is_file()

    def resolve(self, storage_path: str) -> str:
        org_id = require_current_scope().org_id
        # Docker records `/app/uploads/...`, while a worktree started directly
        # on the host stores the copied files under its configured upload dir.
        # Paths inside `self._upload_dir` must stay inside the active tenant's
        # directory (or legacy flat `upload_dir/<name>` only for `default`).
        # External fixture paths outside `self._upload_dir` continue to work.
        upload_root = Path(self._upload_dir).resolve()
        org_root = (upload_root / safe_org_segment(org_id)).resolve()
        path = Path(storage_path)
        resolved = path.resolve()

        if resolved.is_relative_to(upload_root):
            in_org = (
                org_root.is_relative_to(upload_root)
                and resolved.is_relative_to(org_root)
                and resolved != org_root
            )
            in_legacy_default = org_id == "default" and resolved.parent == upload_root
            if not (in_org or in_legacy_default):
                logger.warning(
                    "Refused to resolve file outside org %s upload dir: %s", org_id, storage_path
                )
                return str(org_root / ".cross-tenant-denied")
            if path.is_file():
                return str(path)
        elif path.is_file():
            return str(path)

        if org_root.is_relative_to(upload_root) and path.name and path.name not in (".", ".."):
            org_fallback = (org_root / path.name).resolve()
            if org_fallback.is_relative_to(org_root) and org_fallback.is_file():
                return str(org_fallback)
            if org_id == "default":
                legacy_fallback = (upload_root / path.name).resolve()
                if (
                    legacy_fallback.is_relative_to(upload_root)
                    and legacy_fallback.parent == upload_root
                    and legacy_fallback.is_file()
                ):
                    return str(legacy_fallback)
        return str(path)

    def read_fingerprint(self, storage_path: str) -> tuple[int, int]:
        stat = Path(storage_path).stat()
        return stat.st_size, stat.st_mtime_ns

    def compute_sha256(self, storage_path: str) -> str:
        # Streamed in fixed-size chunks: a long PDF is never whole in memory.
        digest = hashlib.sha256()
        with open(self.resolve(storage_path), "rb") as f:
            for chunk in iter(lambda: f.read(_HASH_CHUNK_SIZE), b""):
                digest.update(chunk)
        return digest.hexdigest()
