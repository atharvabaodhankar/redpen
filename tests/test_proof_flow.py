import pytest

from redpen.sandbox.client import LocalSandbox
from redpen.sandbox.runner import RunResult
from tests.fakes import FakeBot, FakeGitHub, pr_payload
from tests.scripted_model import ScriptedChatModel, call
from tests.test_agent_flow import DIFF

REPO = {"app.py": "def avg(xs):\n    return sum(xs) / len(xs)\n"}
FAILING = "from app import avg\n\ndef test_empty():\n    assert avg([]) == 0\n"
PASSING = "from app import avg\n\ndef test_pair():\n    assert avg([1, 3]) == 2\n"


def finding(title, proof, **more):
    return more | {
        "path": "app.py",
        "line": 2,
        "severity": "must_fix",
        "title": title,
        "problem": "p",
        "fix": "f",
        "if_skipped": "s",
        "confidence": 0.7,
        "proof_test_path": proof,
    }


async def test_proven_finding_is_badged_and_disproven_one_dropped():
    gh = FakeGitHub(diff=DIFF)
    gh.repo_files = REPO
    review = {
        "summary": "Adds avg.",
        "walkthrough": [],
        "risks": [],
        "findings": [
            finding("Crash on empty list", "redpen_proofs/test_empty.py"),
            finding("Wrong average", "redpen_proofs/test_pair.py"),
            finding("Claims proof it never ran", "redpen_proofs/test_ghost.py"),
        ],
    }
    model = ScriptedChatModel(
        script=[
            call(
                "prove_bug", {"test_path": "redpen_proofs/test_empty.py", "test_code": FAILING}, 1
            ),
            call("prove_bug", {"test_path": "redpen_proofs/test_pair.py", "test_code": PASSING}, 2),
            call("Review", review, 3),
        ]
    )
    bot = FakeBot(gh, model, sandbox_url="local", public_url="https://rp.example")
    await bot.handle("pull_request", pr_payload())

    [posted] = gh.reviews
    bodies = [c["body"] for c in posted["comments"]]
    proven = [b for b in bodies if "Must fix, proven · Crash on empty list" in b]
    assert proven and "ZeroDivisionError" in proven[0]
    assert not any("Wrong average" in b for b in bodies)  # its test passed: not a bug
    ghost = next(b for b in bodies if "never ran" in b)
    assert "Proven" not in ghost  # a claimed proof that never ran earns no badge
    assert "proven=1" in gh.summaries[0] and bot.store.reviews[0]["proven"] == 1
    assert model.seen[1][-1].content.startswith("proven")


def review_with(*findings, tests=("empty",)):
    """A review whose agent proved a bug with each test, then reported these findings."""
    runs = [
        call("prove_bug", {"test_path": f"redpen_proofs/test_{t}.py", "test_code": FAILING}, i)
        for i, t in enumerate(tests)
    ]
    review = {"summary": "Adds avg.", "walkthrough": [], "risks": [], "findings": list(findings)}
    gh = FakeGitHub(diff=DIFF)
    gh.repo_files = REPO
    bot = FakeBot(gh, ScriptedChatModel(script=[*runs, call("Review", review, 9)]))
    return gh, bot


class FakeSandbox:
    """The test fails on the PR's code; with a fix it does whatever `with_fix` says."""

    def __init__(self, with_fix="not_reproduced"):
        self.with_fix, self.fixes = with_fix, []

    async def prove(self, tarball, test_path, test_code, fix=None):
        if fix is None:
            return RunResult("proven", "ZeroDivisionError")
        self.fixes.append(fix)
        return RunResult(self.with_fix, "ran with the fix")


EMPTY = "redpen_proofs/test_empty.py"
FIX = "    return sum(xs) / len(xs) if xs else 0"


@pytest.mark.parametrize(
    ("verdict", "offered", "says", "tested"),
    [
        ("not_reproduced", True, "passes with it", True),
        ("proven", False, "still failed with it", False),
        ("inconclusive", True, None, False),  # an outage says nothing about the fix
    ],
)
async def test_a_suggestion_is_tested_before_it_is_offered(verdict, offered, says, tested):
    gh, bot = review_with(finding("Crash on empty list", EMPTY, suggestion=FIX))
    bot.sandbox = FakeSandbox(verdict)
    await bot.handle("pull_request", pr_payload())
    body = gh.reviews[0]["comments"][0]["body"]
    assert ("```suggestion" in body) is offered
    assert ("proven, fix tested ·" in body) is ("fix tested" in gh.summaries[0]) is tested
    assert says in body if says else "with it" not in body
    assert bot.store.reviews[0]["found"][0]["fix_tested"] is tested
    [fix] = bot.sandbox.fixes
    assert (fix.path, fix.line, fix.end_line, fix.text) == ("app.py", 2, 2, FIX)


async def test_one_test_behind_two_findings_judges_neither_fix():
    both = [finding(t, EMPTY, suggestion=FIX) for t in ("Crash", "Also crash")]
    gh, bot = review_with(*both)
    bot.sandbox = FakeSandbox("proven")
    await bot.handle("pull_request", pr_payload())
    assert bot.sandbox.fixes == []
    assert all("```suggestion" in c["body"] for c in gh.reviews[0]["comments"])


async def test_a_real_fix_makes_the_real_test_pass():
    gh, bot = review_with(finding("Crash on empty list", EMPTY, suggestion=FIX))
    bot.sandbox = LocalSandbox()
    await bot.handle("pull_request", pr_payload())
    body = gh.reviews[0]["comments"][0]["body"]
    assert "ZeroDivisionError" in body and "1 passed" in body
