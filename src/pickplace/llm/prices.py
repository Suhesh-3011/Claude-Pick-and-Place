"""API prices, in US dollars per million tokens.

Checked on Nov 16, 2026 against Anthropic's pricing page. Recheck before any
experiment run and record the check date in the pre-registration.

A model that is not listed here has no price, and the cost ledger refuses to
run it: spending money on a model whose cost cannot be computed is never
allowed.
"""

from __future__ import annotations

from dataclasses import dataclass

PRICES_CHECKED = "2026-11-16"


@dataclass(frozen=True)
class Price:
    input: float
    output: float
    cache_write: float  # 5-minute cache write
    cache_read: float
    # Haiku 5.5 charges more once a single prompt passes this many tokens.
    long_prompt_threshold: int | None = None
    long_prompt_multiplier: float = 1.0


PRICES: dict[str, Price] = {
    "claude-haiku-5-5": Price(
        input=0.10,
        output=0.50,
        cache_write=0.125,
        cache_read=0.01,
        long_prompt_threshold=100_000,
        long_prompt_multiplier=5.0,
    ),
    "claude-sonnet-5-5": Price(input=2.00, output=10.00, cache_write=2.50, cache_read=0.10),
}


@dataclass(frozen=True)
class Usage:
    """Token counts for one API call, as reported in the response's usage field."""

    input_tokens: int = 0  # uncached input
    output_tokens: int = 0
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0

    @property
    def prompt_tokens(self) -> int:
        return self.input_tokens + self.cache_creation_input_tokens + self.cache_read_input_tokens

    def __add__(self, other: Usage) -> Usage:
        return Usage(
            self.input_tokens + other.input_tokens,
            self.output_tokens + other.output_tokens,
            self.cache_creation_input_tokens + other.cache_creation_input_tokens,
            self.cache_read_input_tokens + other.cache_read_input_tokens,
        )

    @classmethod
    def from_response(cls, usage: object) -> Usage:
        """Read the SDK's usage object (or anything with the same attribute names)."""
        return cls(
            int(getattr(usage, "input_tokens", 0) or 0),
            int(getattr(usage, "output_tokens", 0) or 0),
            int(getattr(usage, "cache_creation_input_tokens", 0) or 0),
            int(getattr(usage, "cache_read_input_tokens", 0) or 0),
        )


class UnknownModel(KeyError):
    """The model has no listed price, so its cost cannot be computed."""


def price_for(model: str) -> Price:
    try:
        return PRICES[model]
    except KeyError:
        raise UnknownModel(f"no price listed for {model!r}; add it to llm/prices.py") from None


def cost(model: str, usage: Usage) -> float:
    """Dollar cost of one API call."""
    price = price_for(model)
    scale = 1.0
    threshold = price.long_prompt_threshold
    if threshold is not None and usage.prompt_tokens > threshold:
        scale = price.long_prompt_multiplier
    dollars = (
        usage.input_tokens * price.input
        + usage.output_tokens * price.output
        + usage.cache_creation_input_tokens * price.cache_write
        + usage.cache_read_input_tokens * price.cache_read
    )
    return dollars * scale / 1_000_000
