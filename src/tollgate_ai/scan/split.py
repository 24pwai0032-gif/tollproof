"""Give every token that was paid for one name. docs/METHOD.md section 3 has the rules.

The cache always covers the beginning of the prompt. So the prompt is kept as a list of pieces,
oldest first, and the position of a token decides what it cost.
"""

from dataclasses import dataclass, field

from tollgate_ai.logs.prices import Prices, prices_for
from tollgate_ai.logs.reader import Compaction, Event, Message, Note, Reply, Result, Usage

PARTS = (
    "start",
    "messages",
    "notes",
    "command_output",
    "file_reads",
    "other_tools",
    "thinking",
    "replies",
    "tool_calls",
)


@dataclass(slots=True)
class Piece:
    """The tokens from `start` to `end` of the prompt."""

    part: str
    start: float
    end: float

    @property
    def tokens(self) -> float:
        return self.end - self.start


@dataclass(slots=True)
class Bill:
    """What one reply paid for."""

    reply: Reply
    prices: Prices | None
    starts_over: bool  # the first reply of a file, or the first after a compaction or a cut
    cut: bool
    results: list[tuple[Result, Piece]]  # tool results that are new in this prompt
    parts: dict[str, float] = field(default_factory=lambda: dict.fromkeys(PARTS, 0.0))
    counts: bool = True

    @property
    def usage(self) -> Usage:
        return self.reply.usage

    def paid(self, start: float, end: float) -> float:
        """What the tokens from `start` to `end` of the prompt cost, if we know the price."""
        if self.prices is None:
            return 0.0
        dollars, position = 0.0, 0
        for tokens, price in (
            (self.usage.cache_read, self.prices.cache_read),
            (self.usage.written, self.prices.write),
            (self.usage.fresh, self.prices.fresh),
        ):
            inside = min(end, position + tokens) - max(start, position)
            dollars += max(0.0, inside) * price
            position += tokens
        return dollars


def split(events: list[Event]) -> list[Bill]:
    """One bill for each reply of a log file, in order."""
    bills: list[Bill] = []
    context = _Context()
    new: list[Result | Message | Note] = []
    starts_over = True
    for event in events:
        if isinstance(event, Compaction):
            starts_over = True
        elif isinstance(event, Reply):
            bills.append(context.bill(event, new, starts_over))
            new, starts_over = [], False
        elif isinstance(event, Result | Message | Note):
            new.append(event)
    return bills


class _Context:
    """The prompt so far."""

    def __init__(self) -> None:
        self.pieces: list[Piece] = []
        self.tokens = dict.fromkeys(PARTS, 0.0)  # how many tokens each part has in it
        self.size = 0

    def bill(self, reply: Reply, new: list[Result | Message | Note], starts_over: bool) -> Bill:
        usage = reply.usage
        cut = not starts_over and usage.prompt < self.size
        added: list[Piece] = []
        if starts_over or cut:
            self.__init__()
            self.add(usage.prompt, [], otherwise="start")
        else:
            wanted = [(event.part, event.characters) for event in new]
            added = self.add(usage.prompt - self.size, wanted, otherwise="messages")

        bill = Bill(
            reply,
            prices_for(reply.model, usage),
            starts_over or cut,
            cut,
            [pair for pair in zip(new, added, strict=False) if isinstance(pair[0], Result)],
        )
        if bill.prices:
            self.charge_prompt(bill, bill.prices)

        written = self.add(usage.thinking, [], otherwise="thinking")
        blocks = [(block.part, block.characters) for block in reply.blocks]
        written += self.add(usage.output - usage.thinking, blocks, otherwise="replies")
        if bill.prices:
            for piece in written:
                bill.parts[piece.part] += piece.tokens * bill.prices.output
        return bill

    def add(self, tokens: int, wanted: list[tuple[str, int]], otherwise: str) -> list[Piece]:
        """Share new tokens by number of characters. Without any characters all are `otherwise`."""
        characters = sum(count for _, count in wanted)
        if not characters:
            wanted, characters = [*wanted, (otherwise, 1)], 1
        added = []
        end = float(self.size)
        for part, count in wanted:
            piece = Piece(part, end, end + tokens * count / characters)
            added.append(piece)
            self.tokens[part] += piece.tokens
            end = piece.end
        self.pieces += added
        self.size += tokens
        return added

    def charge_prompt(self, bill: Bill, prices: Prices) -> None:
        """Charge everything as if it came from the cache. Then correct what did not.

        That is a lot faster than going through all pieces, because most replies read almost
        everything from the cache.
        """
        for part, tokens in self.tokens.items():
            bill.parts[part] = tokens * prices.cache_read
        for piece in reversed(self.pieces):
            if piece.end <= bill.usage.cache_read:
                break
            paid = bill.paid(piece.start, piece.end)
            bill.parts[piece.part] += paid - piece.tokens * prices.cache_read
