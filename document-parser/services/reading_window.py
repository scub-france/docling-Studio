"""The window a turn asks its model for (#462, #484).

A prompt holds a round of sections and what a use case says around them: its
rules, its outline, the earlier turns, the question. That overhead is the
use case's; the sum is one formula, so Ask and Chat size their windows the
same way.
"""

from __future__ import annotations

import math

from domain.ask import ANSWER_MAX_TOKENS

MIN_CONTEXT_TOKENS = 8192
MAX_CONTEXT_TOKENS = 32768
# Tokens are estimated at four characters each. Tables, numbers and languages
# other than English run nearer three: the window keeps that much room, so a
# dense round is not cut by the model's host, which would drop the rules first.
PROMPT_MARGIN = 1.5


def size_context(sections_per_round: int, read_tokens: int, overhead_tokens: int) -> int:
    """The window a turn asks its model for: a full round of sections, what
    goes around them, and the answer. Never under the 8k a small model is
    run with, never over what a laptop holds."""
    prompt = sections_per_round * read_tokens + overhead_tokens
    needed = math.ceil(prompt * PROMPT_MARGIN) + ANSWER_MAX_TOKENS
    return max(MIN_CONTEXT_TOKENS, min(MAX_CONTEXT_TOKENS, needed))


def size_round(context_tokens: int, overhead_tokens: int) -> int:
    """Tokens of sections one prompt can carry in a window of `context_tokens`."""
    return int((context_tokens - ANSWER_MAX_TOKENS) / PROMPT_MARGIN) - overhead_tokens
