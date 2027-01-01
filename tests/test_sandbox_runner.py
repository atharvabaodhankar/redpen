import shutil

import pytest

from redpen.sandbox.runner import run_test

APP = "def avg(xs):\n    return sum(xs) / len(xs)\n"


@pytest.fixture
def repo(tmp_path):
    (tmp_path / "app.py").write_text(APP)
    return tmp_path


def test_failing_test_proves_the_bug(repo):
    r = run_test(
        repo,
        "redpen_proof_test.py",
        "from app import avg\n\ndef test_empty():\n    assert avg([]) == 0\n",
    )
    assert r.verdict == "proven" and "ZeroDivisionError" in r.output


def test_passing_test_means_not_reproduced(repo):
    r = run_test(
        repo,
        "redpen_proof_test.py",
        "from app import avg\n\ndef test_ok():\n    assert avg([2, 4]) == 3\n",
    )
    assert r.verdict == "not_reproduced"


def test_missing_dependency_is_inconclusive(repo):
    r = run_test(
        repo, "redpen_proof_test.py", "import notinstalled\n\ndef test_x():\n    assert False\n"
    )
    assert r.verdict == "inconclusive"


def test_refuses_paths_outside_and_unknown_types(repo):
    assert run_test(repo, "../x_test.py", "").verdict == "inconclusive"
    assert run_test(repo, "x_test.rb", "").verdict == "inconclusive"


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_node_test_runner(repo):
    (repo / "avg.mjs").write_text(
        "export const avg = xs => xs.reduce((a, b) => a + b, 0) / xs.length;\n"
    )
    code = (
        "import { test } from 'node:test';\nimport assert from 'node:assert';\n"
        "import { avg } from './avg.mjs';\n"
        "test('empty', () => assert.strictEqual(avg([]), 0));\n"
    )
    assert run_test(repo, "redpen_proof.test.mjs", code).verdict == "proven"


def test_background_processes_die_with_the_test(repo, tmp_path):
    import time

    marker = tmp_path / "still_alive"
    code = (
        "import subprocess, sys\n\n"
        "def test_spawn():\n"
        "    subprocess.Popen([sys.executable, '-c', "
        f'\'import time; time.sleep(2); open(r"{marker}", "w").write("x")\'])\n'
        "    assert False\n"
    )
    assert run_test(repo, "redpen_proofs/test_spawn.py", code).verdict == "proven"
    time.sleep(3)
    assert not marker.exists()
