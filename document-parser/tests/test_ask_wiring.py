"""Ask (#462), the wiring: what the composition root builds from the
settings, and how a change saved in Settings takes effect without a restart."""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest

from bootstrap import builder as builder_module
from bootstrap import factories
from bootstrap.builder import AppStateBuilder
from domain.app_config import AskModelConfig
from domain.mcp_config import McpRuntimeConfig
from infra.settings import settings
from persistence import database
from services.ask_prompt import PROMPT_OVERHEAD_TOKENS
from services.reading_window import size_context

_MODEL = AskModelConfig(enabled=True, ollama_host="http://ollama:11434", ollama_model="qwen3:4b")


async def _boot(tmp_path, monkeypatch, **changes) -> tuple[AppStateBuilder, list]:
    """Boot the application on an empty database in `tmp_path`."""
    defaults = {
        "db_path": str(tmp_path / "boot.db"),
        "upload_dir": str(tmp_path / "uploads"),
        "deployment_mode": "self-hosted",
        # The local converter imports docling, which the plain test job does not install.
        "conversion_engine": "remote",
        "neo4j_uri": "",
        "opensearch_url": "",
        "embedding_url": "",
        "mcp_enabled": False,
        "ask_model_enabled": False,
        "ask_ranker": "lexical",
        "ask_provider": "ollama",
    }
    booted = replace(settings, **{**defaults, **changes})
    # `build()` points the persistence module at the database: restored after.
    monkeypatch.setattr(database, "DB_PATH", database.DB_PATH)
    monkeypatch.setattr(database, "_DEFAULT_EMBEDDER", database._DEFAULT_EMBEDDER)
    monkeypatch.setattr(builder_module, "settings", booted)
    monkeypatch.setattr(factories, "settings", booted)
    published: list = []
    builder = AppStateBuilder(publish=published.append)
    await builder.build()
    return builder, published


async def test_without_a_model_ask_is_wired_at_level_find(tmp_path, monkeypatch):
    builder, _ = await _boot(tmp_path, monkeypatch)

    service = builder.state.ask_service
    assert (service.level, service.model_id) == ("find", None)
    diagnostics = (await builder.state.app_config_service.get_ask_model()).diagnostics
    assert diagnostics.available is False
    assert diagnostics.provenance == "sections ranked lexically (BM25)"


async def test_the_environment_can_turn_the_model_on(tmp_path, monkeypatch):
    builder, _ = await _boot(
        tmp_path, monkeypatch, ask_model_enabled=True, ollama_model="granite4.1:3b"
    )

    service = builder.state.ask_service
    assert (service.level, service.model_id) == ("answer", "granite4.1:3b")


async def test_the_stub_model_answers_whatever_the_model_settings_say(tmp_path, monkeypatch):
    builder, _ = await _boot(tmp_path, monkeypatch, ask_provider="stub")

    assert (builder.state.ask_service.level, builder.state.ask_service.model_id) == (
        "answer",
        "stub",
    )


async def test_a_model_saved_in_settings_takes_effect_without_a_restart(tmp_path, monkeypatch):
    builder, published = await _boot(tmp_path, monkeypatch)
    before = builder.state.ask_service

    view = await builder.state.app_config_service.update_ask_model(_MODEL)

    after = builder.state.ask_service
    assert after is not before
    assert (after.level, after.model_id) == ("answer", "qwen3:4b")
    assert view.diagnostics.available is True
    # One rebind: what the routes resolve next is the new container.
    assert published[-1].ask_service is after

    await builder.state.app_config_service.update_ask_model(
        replace(_MODEL, ollama_model="qwen3:8b")
    )
    assert builder.state.ask_service.model_id == "qwen3:8b"

    await builder.state.app_config_service.reset_ask_model()
    assert (builder.state.ask_service.level, builder.state.ask_service.model_id) == ("find", None)


async def test_a_saved_model_is_applied_again_at_the_next_start(tmp_path, monkeypatch):
    builder, _ = await _boot(tmp_path, monkeypatch)
    await builder.state.app_config_service.update_ask_model(_MODEL)

    restarted, _ = await _boot(tmp_path, monkeypatch)

    assert (restarted.state.ask_service.level, restarted.state.ask_service.model_id) == (
        "answer",
        "qwen3:4b",
    )


async def test_a_turn_reads_with_the_mcp_budgets_and_follows_them(tmp_path, monkeypatch):
    builder, _ = await _boot(
        tmp_path, monkeypatch, ask_sections_per_round=2, mcp_max_rounds=4, mcp_max_read_tokens=900
    )

    config = builder.state.ask_service.config
    assert (config.sections_per_round, config.max_reads, config.read_tokens) == (2, 4, 900)

    await builder.state.mcp_config_service.update_config(
        McpRuntimeConfig(max_rounds=7, max_read_tokens=4000, studio_base_url="", enabled=False)
    )

    config = builder.state.ask_service.config
    # A section is read up to the default read, itself under the ceiling.
    assert (config.sections_per_round, config.max_reads, config.read_tokens) == (2, 7, 1200)


async def test_changing_the_budgets_keeps_the_model_and_changing_the_model_keeps_the_budgets(
    tmp_path, monkeypatch
):
    builder, _ = await _boot(tmp_path, monkeypatch)

    await builder.state.app_config_service.update_ask_model(_MODEL)
    await builder.state.mcp_config_service.update_config(
        McpRuntimeConfig(max_rounds=9, max_read_tokens=4000, studio_base_url="", enabled=False)
    )
    assert builder.state.ask_service.model_id == "qwen3:4b"

    await builder.state.app_config_service.update_ask_model(
        replace(_MODEL, ollama_model="qwen3:8b")
    )
    assert builder.state.ask_service.config.max_reads == 9


async def test_auto_keeps_ask_on_where_torch_is_not_installed(tmp_path, monkeypatch):
    monkeypatch.setattr(factories, "has_cross_encoder_deps", lambda: False)

    builder, _ = await _boot(tmp_path, monkeypatch, ask_ranker="auto")

    assert builder.state.ask_service.level == "find"


async def test_ask_is_off_when_the_ranker_asked_for_cannot_be_built(tmp_path, monkeypatch):
    monkeypatch.setattr(factories, "has_cross_encoder_deps", lambda: False)

    builder, _ = await _boot(
        tmp_path, monkeypatch, ask_ranker="cross-encoder", ask_model_enabled=True
    )

    assert builder.state.ask_service.level == "off"
    diagnostics = (await builder.state.app_config_service.get_ask_model()).diagnostics
    assert (diagnostics.provenance, diagnostics.available) == ("no section ranker", False)


@pytest.mark.parametrize("field", ["ask_service", "app_config_service", "mcp_config_service"])
async def test_the_container_carries_what_the_routes_need(tmp_path, monkeypatch, field):
    builder, _ = await _boot(tmp_path, monkeypatch)

    assert getattr(builder.state, field) is not None


async def test_the_ranker_keeps_its_own_thread_through_every_rebuild(tmp_path, monkeypatch):
    builder, _ = await _boot(tmp_path, monkeypatch)
    before = builder.state.ask_service

    await builder.state.app_config_service.update_ask_model(_MODEL)

    after = builder.state.ask_service
    assert after is not before
    executor = after._rank_executor
    assert isinstance(executor, ThreadPoolExecutor)
    assert executor is before._rank_executor
    # One ranking at a time, apart from the threads everything else shares.
    assert executor._max_workers == 1
    assert (
        executor.submit(lambda: threading.current_thread().name).result().startswith("ask-ranker")
    )


async def test_the_window_asked_of_the_model_follows_the_budgets(tmp_path, monkeypatch):
    builder, _ = await _boot(tmp_path, monkeypatch)
    # Three sections of 1,200 tokens, with room for text denser than the estimate.
    assert builder.state.ask_service.config.context_tokens == size_context(
        3, 1200, PROMPT_OVERHEAD_TOKENS
    )
    assert 8192 < builder.state.ask_service.config.context_tokens < 12000

    wide, _ = await _boot(tmp_path, monkeypatch, ask_sections_per_round=8)

    config = wide.state.ask_service.config
    assert config.context_tokens == size_context(8, config.read_tokens, PROMPT_OVERHEAD_TOKENS)
    assert 8 * config.read_tokens < config.context_tokens <= 32768
