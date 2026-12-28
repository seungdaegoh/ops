"""One time limit for every call into extension code: checks, roles and hooks."""
import contextlib
import sys
import threading

TIMEOUT_SECONDS = 600      # settings: check_timeout_seconds


class CheckTimeout(Exception):
    """Extension code did not come back in time; it is left running in a thread that ends with the process."""


def timeout_of(ctx):
    value = ctx.config.get("check_timeout_seconds", TIMEOUT_SECONDS)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        raise ValueError("check_timeout_seconds must be a positive number")
    return value


def call(timeout, handler, *args):
    """Run extension code with a time limit; what it prints must not end up inside the JSON answer of the command."""
    box = {}

    def run():
        try:
            box["answer"] = handler(*args)
        except BaseException as exc:  # noqa: BLE001  also SystemExit: it must not end the command silently
            box["error"] = exc if isinstance(exc, Exception) else RuntimeError("%s: %s" % (type(exc).__name__, exc))

    with contextlib.redirect_stdout(sys.stderr):
        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        thread.join(timeout)
    if thread.is_alive():
        raise CheckTimeout("did not finish within %g seconds" % timeout)
    if "error" in box:
        raise box["error"]
    return box["answer"]
