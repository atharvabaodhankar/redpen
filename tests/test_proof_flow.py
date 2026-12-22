from tests.fakes import FakeBot, FakeGitHub, pr_payload
from tests.scripted_model import ScriptedChatModel, call
from tests.test_agent_flow import DIFF

REPO = {"app.py": "def avg(xs):\n    return sum(xs) / len(xs)\n"}
FAILING = "from app import avg\n\ndef test_empty():\n    assert avg([]) == 0\n"
PASSING = "from app import avg\n\ndef test_pair():\n    assert avg([1, 3]) == 2\n"


def finding(title, proof):
    return {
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
