"""Run the tests in parallel.

    python tests/quick.py          the quick set: about 370 tests, under 3 minutes. Use it while you work.
    python tests/quick.py --all    every test file. Run it before merging into main.
    python tests/quick.py NAME...  the named files too (for example test_plugins), for the part you changed.

The quick set holds every file that ends within a few seconds and the files of rounds, step kinds, plan order, retries and
the project view. The slow files of plug-ins, roles and stacks are left to --all or to NAME.
"""
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
QUICK = """
test_ai_time test_clock_and_log test_config test_cycle test_extensions test_gate_cli test_instructions
test_internal_skills test_ledger_gate test_ledger_record_conflict test_plan_checks
test_plan_order_and_evidence test_plan_store test_plan_views test_presence test_project_view
test_quiet_work_time test_retry_history test_rounds test_scenario_two_devices test_setup_extensions
test_skill_commands test_stack_plugins_listed test_start_check test_step_counted test_step_kind
test_supervisor_service test_supervisor_workflow test_supervisor_workspace test_usage_logs test_user_time
test_work
""".split()


def run(name):
    if name in PYTEST:
        command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/%s.py" % name]
    else:
        command = [sys.executable, "-m", "unittest", "tests." + name]
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(filter(None, [str(ROOT / "src"), os.environ.get("PYTHONPATH")])))
    done = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True, errors="replace")
    text = done.stdout + done.stderr
    found = re.search(r"^Ran (\d+) test|(\d+) passed", text, re.M)
    return name, done.returncode, int(next(g for g in found.groups() if g)) if found else 0, text


def pytest_style():
    """Files whose tests are plain functions: unittest finds nothing in them."""
    return {path.stem for path in (ROOT / "tests").glob("test_*.py")
            if re.search(r"^def test_", path.read_text(encoding="utf-8"), re.M)}


PYTEST = pytest_style()


def main(argv):
    everything = sorted(path.stem for path in (ROOT / "tests").glob("test_*.py"))
    names = everything if "--all" in argv else sorted(set(QUICK) | {a for a in argv if a != "--all"})
    unknown = [n for n in names if n not in everything]
    if unknown:
        print("no such test file: %s" % ", ".join(unknown))
        return 2
    skipped = []
    try:
        import pytest  # noqa: F401
    except ImportError:
        skipped = [n for n in names if n in PYTEST]
        names = [n for n in names if n not in PYTEST]
    start = time.time()
    with ThreadPoolExecutor(max_workers=os.cpu_count() or 4) as pool:
        results = list(pool.map(run, names))
    failed = [r for r in results if r[1] not in (0, 5)]
    for name, _, _, text in failed:
        print("==== %s\n%s" % (name, text[-2000:]))
    if skipped:
        print("not run without pytest: %s" % ", ".join(skipped))
    print("%d tests in %d files, %.0f s, %d file(s) failed" % (sum(r[2] for r in results), len(results), time.time() - start, len(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
