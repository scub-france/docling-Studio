"""Boot-time database checks: the health probe and the store-key guard."""

from __future__ import annotations

from dataclasses import replace

import pytest

from bootstrap.factories import check_store_secret_key
from infra.secrets.fernet_box import generate_key
from infra.settings import settings
from persistence import database
from persistence.database import init_db, probe_database
from persistence.store_repo import SqliteStoreRepository


@pytest.fixture(autouse=True)
async def setup_db(monkeypatch, tmp_path):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "boot.db"))
    await init_db()


async def _seal_a_password(monkeypatch) -> None:
    monkeypatch.setenv("STORE_SECRET_KEY", generate_key())
    await SqliteStoreRepository().set_connection_password("default", "secret")


async def test_probe_answers_on_a_working_database():
    await probe_database()


async def test_probe_raises_when_the_file_cannot_be_opened(monkeypatch, tmp_path):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "missing" / "dir" / "x.db"))
    with pytest.raises(Exception):  # noqa: B017 — aiosqlite raises sqlite3.OperationalError
        await probe_database()


async def test_no_sealed_password_counts_zero():
    assert await SqliteStoreRepository().count_sealed_passwords() == 0


async def test_a_sealed_password_is_counted(monkeypatch):
    await _seal_a_password(monkeypatch)
    assert await SqliteStoreRepository().count_sealed_passwords() == 1


async def test_boot_refuses_sealed_passwords_without_a_key(monkeypatch):
    await _seal_a_password(monkeypatch)
    monkeypatch.setattr("bootstrap.factories.settings", replace(settings, store_secret_key=""))
    with pytest.raises(RuntimeError, match="STORE_SECRET_KEY is required: 1 store"):
        await check_store_secret_key()


async def test_boot_accepts_no_sealed_password_without_a_key(monkeypatch):
    monkeypatch.setattr("bootstrap.factories.settings", replace(settings, store_secret_key=""))
    await check_store_secret_key()
