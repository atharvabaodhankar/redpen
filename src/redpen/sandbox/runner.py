"""Run one proof test against a checked-out repo and classify the result.

This module only executes code. Isolation comes from where it runs: the sandbox
service (no secrets, no permissions, no internet). Never call it in the main service.
"""

import contextlib
import os
import re
import signal
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from redpen.workspace import Edit, Workspace

Verdict = Literal["proven", "not_reproduced", "inconclusive"]
TIMEOUT_S = 60
MAX_OUTPUT = 4000
# The test could not run at all: missing dependency, broken test, nothing collected.
INCONCLUSIVE = re.compile(
    r"ModuleNotFoundError|ImportError|SyntaxError|ERR_MODULE_NOT_FOUND|Cannot find module"
    r"|collected 0 items|no tests ran|fixture '\w+' not found"
)
RUNNERS = {
    ".py": [sys.executable, "-m", "pytest", "-x", "-q", "-p", "no:cacheprovider"],
    ".mjs": ["node", "--test"],
    ".js": ["node", "--test"],
}


@dataclass
class RunResult:
    verdict: Verdict
    output: str


def prove(tarball: bytes, test_path: str, test_code: str, fix: Edit | None = None) -> RunResult:
    """Run the test on a fresh checkout. With a fix, "proven" means the bug is still there."""
    with Workspace(tarball) as ws:
        if fix is not None:
            try:
                ws.edit(fix)
            except (ValueError, OSError) as e:
                return RunResult("inconclusive", f"could not apply the fix: {e}")
        return run_test(ws.root, test_path, test_code, ran_before=fix is not None)


def run_test(root: Path, test_path: str, test_code: str, ran_before: bool = False) -> RunResult:
    """ran_before: this test ran without the fix, so if it cannot run now, the fix broke it."""
    suffix = Path(test_path).suffix
    if suffix not in RUNNERS:
        return RunResult("inconclusive", f"unsupported test file type: {suffix}")
    target = (root / test_path).resolve()
    if not target.is_relative_to(root.resolve()):
        return RunResult("inconclusive", "test path outside repository")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(test_code)
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(root),
        "PYTHONPATH": f"{root}{os.pathsep}{root / 'src'}",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    # Own process group, so anything the test starts dies with it.
    proc = subprocess.Popen(
        [*RUNNERS[suffix], str(target)],
        cwd=root,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=True,
    )
    try:
        out, _ = proc.communicate(timeout=TIMEOUT_S)
    except subprocess.TimeoutExpired:
        out = None
    finally:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGKILL)
        proc.wait()
    if out is None:
        return RunResult("inconclusive", f"timed out after {TIMEOUT_S}s")
    output = out[-MAX_OUTPUT:]
    if proc.returncode == 0:
        return RunResult("not_reproduced", output)
    could_not_run = not ran_before and INCONCLUSIVE.search(output)
    return RunResult("inconclusive" if could_not_run else "proven", output)
