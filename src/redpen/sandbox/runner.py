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


def run_test(root: Path, test_path: str, test_code: str) -> RunResult:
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
    return RunResult("inconclusive" if INCONCLUSIVE.search(output) else "proven", output)
