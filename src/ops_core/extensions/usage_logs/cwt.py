"""CWT, cost-weighted tokens: token counts times the weights of the model that used them (cwt_weights.json), so that a
cheaper model shows as cheaper without any amount of money. A model without weights has no CWT: its tokens are reported as
unknown, never counted as 0 or 1."""
import json
import re
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=None)
def weights():
    return json.loads(Path(__file__).with_name("cwt_weights.json").read_text(encoding="utf-8"))["models"]


def add(turn, model, fresh=0, write=0, write_long=0, cache_read=0, output=0):
    """Add one response to the turn. `fresh` is input that was neither read from nor written to a cache."""
    name = re.sub(r"\[[^\]]*\]$|-\d{8}$", "", str(model or ""))
    row = weights().get(name)
    if row is None:
        turn.cwt_unknown += fresh + write + write_long + output
        return
    counts = (fresh, write, write_long, cache_read, output)
    factors = row["w"]
    if "over" in row and fresh + write + write_long + cache_read > row["over"][0]:
        factors = row["over"][1]
    turn.cwt = (turn.cwt or 0) + sum(count * factor for count, factor in zip(counts, factors))
