"""Composition root — builds the application's typed state container.

`AppStateBuilder` is the entry point (`main.lifespan`); the factories are
re-exported because the wiring tests patch settings and assert on the adapter
each engine selects.
"""

from bootstrap.builder import AppStateBuilder
from bootstrap.factories import (
    build_chat_model,
    build_chunker,
    build_converter,
    build_env_reasoning_config,
    build_section_ranker,
)

__all__ = [
    "AppStateBuilder",
    "build_chat_model",
    "build_chunker",
    "build_converter",
    "build_env_reasoning_config",
    "build_section_ranker",
]
