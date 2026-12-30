"""What a reply costs at list prices. The prices themselves are in prices.toml."""

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from tollproof.logs.reader import Usage

_LIST: dict[str, Any] = tomllib.loads(
    Path(__file__).with_name("prices.toml").read_text(encoding="utf-8")
)
MODELS: dict[str, dict[str, float]] = _LIST["models"]


@dataclass(frozen=True, slots=True)
class Prices:
    """Dollars per token in one reply."""

    fresh: float
    cache_read: float
    write: float  # the average of both kinds of write, weighted by tokens
    output: float


def prices_for(model: str, usage: Usage, many_replies: bool = False) -> Prices | None:
    """The prices of this reply, or None if we do not know them. We never guess one.

    The tokens of many replies together do not show how long each prompt was. So then it is the
    normal price, also for a model that costs more after a long prompt.
    """
    listed = MODELS.get(model)
    if listed is None or not usage.standard:
        return None
    dollars = 1e-6
    if not many_replies and has_long_prompt(model, usage):
        dollars *= listed["long_prompt_costs"]
    if usage.us_only:
        dollars *= _LIST["us_only"]
    writes = usage.write_5m * _LIST["write_5m"] + usage.write_1h * _LIST["write_1h"]
    return Prices(
        fresh=listed["input"] * dollars,
        cache_read=listed["cache_read"] * dollars,
        write=listed["input"] * dollars * writes / usage.written if usage.written else 0.0,
        output=listed["output"] * dollars,
    )


def has_long_prompt(model: str, usage: Usage) -> bool:
    """Is the prompt over the size where this model gets more expensive?"""
    limit = MODELS.get(model, {}).get("long_prompt")
    return limit is not None and usage.prompt > limit


def cost(usage: Usage, prices: Prices) -> float:
    return (
        usage.fresh * prices.fresh
        + usage.cache_read * prices.cache_read
        + usage.written * prices.write
        + usage.output * prices.output
    )
