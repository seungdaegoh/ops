"""Words a plugin declares (`entries` in plugin.json) and the step each one starts. The program decides, not the agent.

A word starts its step only when the request is that word alone, or the word and one of its mode words (then anything).
Other requests that begin with the word are only reported as candidates. No plugin name is known here.
"""
from ops_core.plugin.store import PluginStore
from ops_core.supervisor.skills import list_attached_skills

# Words about connecting and approving stay with `talk`: a plugin may not take them over.
RESERVED = ("approve", "yes", "no", "connect", "attach", "detach", "remove", "add", "talk", "승인", "연결", "해제", "거절")


def words_of(request):
    return " ".join(str(request).split()).casefold()


def declared(ctx):
    """{word: [(plugin name, entry)]} from what the user approved."""
    found = {}
    for plugin in PluginStore(ctx).read()["plugins"]:
        for entry in plugin.get("entries") or []:
            for word in entry["words"]:
                found.setdefault(words_of(word), []).append((plugin["name"], entry))
    return found


def _match(text, table):
    """(word, mode, rest) of an exact use, or None."""
    for word in sorted(table, key=len, reverse=True):
        if text == word:
            return word, None, ""
        if not text.startswith(word + " "):
            continue
        after = text[len(word) + 1:]
        for _, entry in table[word]:
            for mode, spoken in (entry.get("modes") or {}).items():
                for item in sorted(map(words_of, spoken), key=len, reverse=True):
                    if after == item or after.startswith(item + " "):
                        return word, mode, after[len(item):].strip()
    return None


def _typed(ctx, text):
    """A typed declared command whose name is a step of its plugin: (word, rows, mode, rest) or None."""
    name, _, after = text.partition(" ")
    for plugin in PluginStore(ctx).read()["plugins"]:
        if name not in (plugin.get("commands") or []) or name not in plugin["steps"]:
            continue
        entry = next((row for row in plugin.get("entries") or [] if (row.get("skill") or row["step"]) == name), {})
        mode, rest = None, after
        for chosen, spoken in (entry.get("modes") or {}).items():
            for item in map(words_of, spoken):
                if mode is None and (after == item or after.startswith(item + " ")):
                    mode, rest = chosen, after[len(item):].strip()
        return name, [(plugin["name"], {"step": name, "skill": name})], mode, rest
    return None


def step_skills(registry, step):
    """(plugin, attached skill) for a plugin's step: the skill its words name, or the one of its command of the same name."""
    found = []
    for plugin in registry.plugins:
        if step not in (plugin.get("steps") or []):
            continue
        names = {row.get("skill") or row["step"] for row in plugin.get("entries") or [] if row["step"] == step}
        if step in (plugin.get("commands") or []):
            names.add(step)
        for name in sorted(names):
            skills = [item for item in list_attached_skills(registry) if item["name"] == name]
            if len(skills) == 1:
                found.append((plugin["name"], {"name": name, "path": skills[0]["path"]}))
    return found


def resolve(ctx, registry, request):
    """{"kind": "none" | "candidate" | "conflict" | "broken" | "missing" | "entry", ...}"""
    table = declared(ctx)
    said = words_of(request)
    while said.lstrip("/").startswith("talk "):     # `/talk think` handed over as typed is the word `think`
        said = said.lstrip("/")[len("talk "):]
    text = said.lstrip("/")
    typed = _typed(ctx, text) if said.startswith("/") else None
    hit = _match(text, table)
    if typed:
        word, rows, mode, rest = typed
    elif hit is None:
        candidates = sorted({"%s (%s)" % (word, name) for word, rows in table.items() if text.startswith(word + " ")
                             for name, _ in rows})
        return {"kind": "candidate", "candidates": candidates} if candidates else {"kind": "none"}
    else:
        word, mode, rest = hit
        rows = table[word]
    if len(rows) > 1:
        chosen = (ctx.config.get("entries") or {}).get(word)
        picked = [row for row in rows if row[0] == chosen]
        if not picked:
            return {"kind": "conflict", "word": word, "plugins": sorted(name for name, _ in rows)}
        rows = picked
    name, entry = rows[0]
    broken = next((item for item in registry.broken_plugins if item["name"] == name), None)
    if broken:
        return {"kind": "broken", "word": word, "plugin": name, "reason": broken["reason"]}
    wanted = entry.get("skill") or entry["step"]
    skills = [item for item in list_attached_skills(registry) if item["name"] == wanted]
    if len(skills) != 1:
        return {"kind": "missing", "word": word, "plugin": name, "skill": wanted}
    return {"kind": "entry", "word": word, "plugin": name, "step": entry["step"], "mode": mode, "rest": rest,
            "skill": {"name": wanted, "path": skills[0]["path"]}}
