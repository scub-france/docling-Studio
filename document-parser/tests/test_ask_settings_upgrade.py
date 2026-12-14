"""Booting 0.7.5 on the Ask model config a 0.7.4 install saved.

0.7.4 saved it under the `reasoning` namespace, Ollama's model as `model_id`,
with the removed agent's `max_iterations`. The upgrade moves the rows to the
names 0.7.5 reads; the rows no field reads are ignored on load.
"""

from __future__ import annotations

import sqlite3

from persistence import database
from persistence.app_settings_repo import SqliteAppSettingsRepository
from tests.app_config_fakes import TEST_ENV, build_app_config_service

_SAVED_BY_0_7_4 = {
    "enabled": "true",
    "ollama_host": "http://gpu:11434",
    "model_id": "qwen3:8b",
    "max_iterations": "7",
    "provider": "ollama",
}


def _save(path: str, namespace: str, rows: dict[str, str]) -> None:
    with sqlite3.connect(path) as db:
        db.executemany(
            "INSERT INTO app_settings (namespace, key, value) VALUES (?, ?, ?)",
            [(namespace, key, value) for key, value in rows.items()],
        )


def _rows(path: str) -> set[tuple[str, str]]:
    with sqlite3.connect(path) as db:
        return set(db.execute("SELECT namespace, key FROM app_settings"))


async def _boot_on_0_7_4_settings(tmp_path, monkeypatch) -> str:
    path = str(tmp_path / "upgraded.db")
    monkeypatch.setattr(database, "DB_PATH", path)
    await database.init_db()
    _save(path, "reasoning", _SAVED_BY_0_7_4)
    await database.init_db()
    return path


async def test_the_saved_config_moves_to_the_names_ask_reads(tmp_path, monkeypatch):
    path = await _boot_on_0_7_4_settings(tmp_path, monkeypatch)

    assert _rows(path) == {
        ("ask", "enabled"),
        ("ask", "ollama_host"),
        ("ask", "ollama_model"),
        ("ask", "max_iterations"),
        ("ask", "provider"),
    }


async def test_the_upgraded_config_loads_and_the_next_save_drops_the_dead_rows(
    tmp_path, monkeypatch
):
    path = await _boot_on_0_7_4_settings(tmp_path, monkeypatch)
    service = build_app_config_service(repo=SqliteAppSettingsRepository()).service

    config = (await service.get_ask_model()).config
    await service.update_ask_model(config)

    assert (config.enabled, config.ollama_host, config.ollama_model) == (
        True,
        "http://gpu:11434",
        "qwen3:8b",
    )
    assert config.tetra_host == TEST_ENV.tetra_host
    assert ("ask", "max_iterations") not in _rows(path)


async def test_the_upgrade_is_idempotent_and_never_overwrites_a_newer_row(tmp_path, monkeypatch):
    path = await _boot_on_0_7_4_settings(tmp_path, monkeypatch)
    # A 0.7.4 run after the upgrade would save under the old name again.
    _save(path, "reasoning", {"model_id": "older:1b"})

    await database.init_db()

    with sqlite3.connect(path) as db:
        model = db.execute(
            "SELECT value FROM app_settings WHERE namespace = 'ask' AND key = 'ollama_model'"
        ).fetchone()
    assert model == ("qwen3:8b",)
