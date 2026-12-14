"""The box that seals the secrets saved from Settings (#464).

A key typed in the Settings panel must work without any set-up, and must
not sit readable in the database. So the box takes its key from
`STORE_SECRET_KEY` when the install has one, and otherwise from a key file
it creates once beside the database, readable by the server's user only.

What this protects: a copy of the database alone (a backup, an export, a
bug report) does not give the secrets away. What it does not: someone who
reads both the database and the key file reads the secrets, as they would
read a key left in the environment.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from infra.secrets.fernet_box import FernetBox, generate_key
from infra.settings import read_store_secret_key

logger = logging.getLogger(__name__)

_KEY_FILE_NAME = "settings_secret.key"


def build_app_secret_box(db_path: str) -> FernetBox:
    """The box for the secrets of the runtime settings."""
    configured = read_store_secret_key()
    if configured:
        return FernetBox(configured)
    return FernetBox(_read_or_create_key(Path(db_path).resolve().parent / _KEY_FILE_NAME))


def _read_or_create_key(path: Path) -> str:
    if path.exists():
        return path.read_text(encoding="utf-8").strip()
    path.parent.mkdir(parents=True, exist_ok=True)
    key = generate_key()
    # Created with its final rights: never readable by others, even briefly.
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(key)
    logger.info("Created the key that seals the secrets saved from Settings: %s", path)
    return key
