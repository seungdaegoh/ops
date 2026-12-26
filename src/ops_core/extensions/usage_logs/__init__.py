"""Built-in UsageSources: tokens and AI time of the agent tools that worked in this workspace.

Three layers, so that no tool is wired into the accounting:
- readers/ turns one tool's records into `Turn` rows (one small file per tool);
- engine.py applies the same rules to every row (finished turns only, long silences and work time left out, one event id
  per turn) and estimate.py fills a token number in when a tool recorded none;
- the Core ledger records the events, unchanged.

A tool that has no reader can write finished turns to `<state folder>/usage-inbox/*.jsonl` (readers/inbox.py).
No text of a conversation is stored or printed: only character counts are used.
"""
from ops_core.extensions.usage_logs.engine import ReaderSource
from ops_core.extensions.usage_logs.readers import claude_code, codex, inbox

API_VERSION = 1

READERS = (claude_code, codex, inbox)


def register(registry):
    for reader in READERS:
        if not any(source.name == reader.NAME for source in registry.usage_sources):
            registry.add_usage_source(ReaderSource(reader))
