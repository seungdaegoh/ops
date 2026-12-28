"""Where plug-ins attach. Core only reads from it; it never imports a plug-in."""


from ops_core.core import limit
from ops_core.ext.api import Cycle, Step

# Core's own use case: the entry skill `talk` (a person is present) hands a plan item to `work` (the AI alone). The names are
# Core's own stage names, not a domain's. They are reserved: an extension may declare them with the same kind, never another.
BUILTIN_CYCLE = Cycle("core", [Step("talk", "attended"), Step("work", "autonomous")], handoff="plan item id", builtin=True)

CORE_SETTING_KEYS = ("limits", "daily_limits", "timezone", "reset", "user_time", "mode", "state_dir", "extensions",
                     "policy_version", "plan", "check_timeout_seconds", "max_rounds", "entries", "run_limits")


STAGE_POINTS = ("begin", "verify", "improve", "role")  # role is opt-in via step role --use-code


class Registry:
    def __init__(self):
        self.usage_sources = []
        self.span_sources = []
        self.conversation_sources = []
        self.activation_checks = []
        self.watched_files = []
        self.status_sections = []
        self.hooks = {}            # event -> [callable]
        self.open_item_listers = []  # (name, callable (ctx) -> [ids of open items])
        self.task_phases = []      # (name, callable (ctx, task id) -> (project, phase) | None)
        self.start_checks = []     # (name, callable (ctx, task id) -> why not | None)
        self.end_checks = []       # (name, callable (ctx, work state, reports) -> why not | None)
        self.hook_owners = {}      # hook of a plugin -> its name
        self.phase_checks = []     # (name, callable (ctx, project, from, to) -> why not | None)
        self.plan_checks = []      # callables (ctx, item, prior) -> None; raising refuses the plan save (see check_plan_item)
        self.stage_handlers = {point: [] for point in STAGE_POINTS}   # point -> [{name, handler}] (see add_stage_handler)
        self.registering = None    # the plugin whose `register` runs now: its handlers carry its name
        self.registering_steps = None    # ... and the steps it declares
        self.plugins = []          # approved plugins: {name, steps, sha256, source, skills: {role: {name, path, sha256}}}
        self.broken_plugins = []   # {name, steps, roles, reason}: nothing of them runs, their steps cannot be completed
        self.commands = []
        self.cycles = []           # Cycle objects: the use cases
        self.stacks = []           # attached stack metadata; source trees are never copied into Core
        self.skill_dirs = []       # skill documents selected internally by talk, never tool pointers
        self.knowledge_dirs = []   # read-only reference directories selected by talk
        self.span_resolvers = []   # callables (ctx, usage_event) -> [(start, end)] or None, for events stored without spans
        self.deductions = []       # callables (ctx, work_state, start, end) -> {week_start_iso: hours}
        self.config_blocks = {}    # name -> defaults dict: a plug-in's own settings block (its keys are the known keys)
        self.loaded = []           # (module, status, detail)
        self.warnings = []
        self.add_cycle(BUILTIN_CYCLE)   # Core's own talk -> work cycle comes first; extensions attach on top of it

    def add_usage_source(self, source):
        self.usage_sources.append(source)

    def add_span_source(self, source):
        self.span_sources.append(source)

    def add_conversation_source(self, source):
        self.conversation_sources.append(source)

    def add_activation_check(self, check):
        self.activation_checks.append(check)

    def add_watched_file(self, watched):
        self.watched_files.append(watched)

    def add_status_section(self, section):
        self.status_sections.append(section)

    def add_span_resolver(self, resolver):
        self.span_resolvers.append(resolver)

    def add_deduction(self, provider):
        self.deductions.append(provider)

    def add_cycle(self, cycle):
        """Declare a use case. A step name keeps one kind everywhere: the same name as attended in one cycle and autonomous in
        another is refused (the person-time rules would be ambiguous)."""
        kinds = {st.name: st.kind for c in self.cycles for st in c.steps}
        for st in cycle.steps:
            if kinds.get(st.name, st.kind) != st.kind:
                raise ValueError("step %r is already declared as %s" % (st.name, kinds[st.name]))
        if any(c.id == cycle.id for c in self.cycles):
            raise ValueError("cycle %r is already declared%s" % (cycle.id, " (built into Core)" if cycle.id == BUILTIN_CYCLE.id else ""))
        self.cycles.append(cycle)

    def add_stack(self, stack):
        if any(item.get("name") == stack.get("name") for item in self.stacks):
            raise ValueError("stack %r is already registered" % stack.get("name"))
        self.stacks.append(dict(stack))

    def add_skill_dir(self, path):
        path = str(path)
        if path not in self.skill_dirs:
            self.skill_dirs.append(path)

    def add_knowledge(self, path):
        path = str(path)
        if path not in self.knowledge_dirs:
            self.knowledge_dirs.append(path)

    def add_config_block(self, name, defaults):
        """Declare a settings block owned by a plug-in. `block(config, name)` returns defaults overridden by the known keys only;
        `ops checkup` warns about any other key in that block (a typo must not pass silently)."""
        if name in CORE_SETTING_KEYS:
            raise ValueError("%r is a Core setting and cannot be declared by a plug-in" % name)
        if name in self.config_blocks:
            raise ValueError("settings block %r is already declared" % name)
        self.config_blocks[name] = dict(defaults)

    def block(self, config, name):
        values = dict(self.config_blocks[name])
        given = config.get(name) or {}
        values.update({k: v for k, v in given.items() if k in values})
        return values

    def unknown_config_keys(self, config):
        found = ["%s.%s" % (n, k) for n, d in self.config_blocks.items() for k in (config.get(n) or {}) if k not in d]
        if "enabled" in (config.get("user_time") or {}):
            found.append("user_time.enabled (removed: set daily_minutes/weekly_minutes to null for no limit)")
        return found

    def add_command(self, command):
        self.commands.append(command)

    def on(self, event, callback):
        self.hooks.setdefault(event, []).append(callback)
        if self.registering:
            self.hook_owners[callback] = self.registering

    def add_task_phase(self, resolver):
        """`resolver(ctx, task_id)` returns (project code, phase) for an item of the todo this plugin owns, or None."""
        self.task_phases.append((self.registering or "extension", resolver))

    def add_open_items(self, lister):
        """`lister(ctx)` returns the ids of the items still open in the todo this plugin owns."""
        self.open_item_listers.append((self.registering or "extension", lister))

    def add_start_check(self, check):
        """`check(ctx, task_id)` returns why work on this item may not start now, or None. It can only refuse."""
        self.start_checks.append((self.registering or "extension", check))

    def add_end_check(self, check):
        """`check(ctx, state, reports)` returns why this work may not end as completed yet, or None. `state` is the work record
        (`entrypoint` is the step), `reports` the paths given to `step end`. It can only refuse; closing a work as failed or
        abandoned is never held."""
        self.end_checks.append((self.registering or "extension", check))

    def add_phase_check(self, check):
        """`check(ctx, project, from_phase, to_phase)` returns why the phase may not change yet, or None. It can only refuse."""
        self.phase_checks.append((self.registering or "extension", check))

    def add_plan_check(self, check):
        """Declare a rule a plan item must meet before Core saves it. Core's own rules (acceptance, evidence for a completion)
        stay in force; a check can only add a refusal, never lift one."""
        self.plan_checks.append(check)

    def add_stage_handler(self, point, handler):
        """Only for a plugin, and only for the steps its plugin.json names.
        `begin(ctx, request)` returns None or {"instructions", "message"} for a work that starts.
        `verify(ctx, request)` judges the result and returns {"status": "pass"|"fail"|"need_agent", "score", "message",
        "instructions", "result_file"}; only the status is required.
        `improve(ctx, request, verdict)` runs after this plugin's own fail and returns text: what to change in the means (the
        skill or tool that makes the result), not in the result itself. One handler for each point and plugin."""
        if point not in self.stage_handlers:
            raise ValueError("unknown stage point %r; there are: %s" % (point, ", ".join(STAGE_POINTS)))
        if not self.registering:
            raise ValueError("stage handlers come from a plugin (plugin.json and `plugin add`)")
        name = self.registering
        if any(row["name"] == name for row in self.stage_handlers[point]):
            raise ValueError("%s already has a %s handler" % (name, point))
        self.stage_handlers[point].append({"name": name, "handler": handler, "steps": self.registering_steps or ["*"]})

    def check_plan_item(self, ctx, item, prior):
        """Run every plan check on the item as given (`prior` is its saved revision or None). Unlike a lifecycle hook, a check
        decides: it refuses the save by raising ValueError (its message is shown to the caller). Any other exception also
        refuses, naming the check, because a gate that fails open is no gate; detach the stack to remove a broken check."""
        for check in self.plan_checks:
            name = getattr(check, "__name__", repr(check))
            try:
                check(ctx, dict(item), dict(prior) if prior else None)
            except ValueError as exc:
                raise ValueError("plan check %s refused the item: %s" % (name, exc)) from None
            except Exception as exc:  # noqa: BLE001
                raise ValueError("plan check %s failed (%s: %s); the item was not saved" % (name, type(exc).__name__, exc)) from None

    def emit(self, event, ctx, payload=None, note=None):
        """Call every hook of `event`. A failing hook, or one past the time limit of extension code (`check_timeout_seconds`), is
        reported as a warning and never stops the caller.
        Returns how many hooks failed, so a caller whose step is *required* can decide to repeat it later."""
        failed = 0
        for callback in self.hooks.get(event, []):
            owner, state = self.hook_owners.get(callback), "ok"
            self._note(note, owner, event, "started")
            try:
                limit.call(limit.timeout_of(ctx), callback, event, ctx, dict(payload or {}))
            except Exception as e:  # noqa: BLE001  plug-in code must not break accounting
                failed, state = failed + 1, "timeout" if isinstance(e, limit.CheckTimeout) else "failed"
                self.warnings.append("hook %s failed on %s: %s: %s" % (getattr(callback, "__name__", callback), event, type(e).__name__, e))
            self._note(note, owner, event, state)
        return failed

    def _note(self, note, owner, event, state):
        """Record a plugin's hook call. The work is over, so a record that cannot be written is a warning, not a stop."""
        if note and owner:
            try:
                note(owner, event, state)
            except OSError as exc:
                self.warnings.append("the call of %s on %s was not recorded: %s" % (owner, event, exc))
