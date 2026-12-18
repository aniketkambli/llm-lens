"""USD prices per million tokens, used to put a cost on every LLM span.

Cache writes are billed at 1.25x the input price (5-minute cache); cache reads at the listed rate.
Update this table when prices change; unknown models get no cost rather than a wrong one.
"""

from __future__ import annotations

# model id prefix -> (input, output, cache read) in USD per 1M tokens
PRICES: dict[str, tuple[float, float, float]] = {
    "claude-fable-5-2": (8.00, 40.00, 0.20),
    "claude-opus-5-5": (4.00, 20.00, 0.20),
    "claude-sonnet-5-5": (2.00, 10.00, 0.10),
    "claude-haiku-5-5": (0.10, 0.50, 0.01),
}

CACHE_WRITE_MULTIPLIER = 1.25


def price_for(model: str) -> tuple[float, float, float] | None:
    for prefix in sorted(PRICES, key=len, reverse=True):
        if model.startswith(prefix):
            return PRICES[prefix]
    return None


def cost_usd(
    model: str,
    input_tokens: int,
    output_tokens: int,
    cache_read_tokens: int = 0,
    cache_write_tokens: int = 0,
) -> float | None:
    price = price_for(model)
    if price is None:
        return None
    inp, out, cache_read = price
    total = (
        input_tokens * inp
        + output_tokens * out
        + cache_read_tokens * cache_read
        + cache_write_tokens * inp * CACHE_WRITE_MULTIPLIER
    ) / 1_000_000
    return round(total, 6)
