"""The common form every reader returns, and the helpers readers share."""
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import List, Optional

IDLE_GAP_MINUTES = 20  # silence inside a turn longer than this counts only this much


class FormatError(ValueError):
    """A record exists but cannot be read: reported, never silently estimated."""


@dataclass
class Turn:
    id: str                           # ledger event id: "turn:<...>" or "sub:<...>"
    tool: str
    start: datetime
    end: datetime
    session: Optional[str] = None
    model: Optional[str] = None
    tokens: Optional[int] = None      # None = the tool recorded no token number
    cache_read: int = 0
    cwt: Optional[float] = None       # cost-weighted tokens of the responses whose model has weights
    cwt_unknown: int = 0              # tokens of the responses whose model has none
    wide_chars: int = 0               # Hangul, Han, Kana: about one token each
    narrow_chars: int = 0             # everything else: about four per token
    waits: List[tuple] = field(default_factory=list)   # the person was answering a question
    idles: List[tuple] = field(default_factory=list)   # silence beyond the cap
    done: bool = False                # the tool says the turn ended, or a later one started
    last: Optional[datetime] = None

    def advance(self, at, answers_question=False):
        """Extend the turn to `at`. A silence beyond the cap is taken out, unless it is the wait for an answer."""
        last = self.last or self.start
        cap = timedelta(minutes=IDLE_GAP_MINUTES)
        if at - last > cap and not answers_question:
            self.idles.append((last + cap, at))
        self.last = max(last, at)
        self.end = max(self.end, at)

    def count_text(self, text):
        wide = sum(1 for c in text if is_wide(c))
        self.wide_chars += wide
        self.narrow_chars += len(text) - wide


def is_wide(char):
    code = ord(char)
    return (0x1100 <= code <= 0x11FF or 0x3040 <= code <= 0x30FF or 0x3130 <= code <= 0x318F
            or 0x3400 <= code <= 0x4DBF or 0x4E00 <= code <= 0x9FFF or 0xAC00 <= code <= 0xD7A3)


def parse_ts(text):
    at = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    if at.tzinfo is None:
        raise FormatError("a time needs a time zone: %s" % text)
    return at


def recent_files(folder, pattern, since):
    return [p for p in sorted(folder.glob(pattern), key=lambda p: (p.stat().st_mtime, str(p)))
            if p.stat().st_mtime >= since.timestamp()]
