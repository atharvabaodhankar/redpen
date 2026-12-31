from redpen.agent import agent_review
from redpen.meter import Meter
from redpen.tools import make_tools
from redpen.workspace import Workspace
from tests.helpers import make_tarball
from tests.scripted_model import ScriptedChatModel, call

FILES = {"app.py": "def avg(xs):\n    return sum(xs) / len(xs)\n", "use.py": "avg([])\n"}

REVIEW = {
    "summary": "Adds an average helper.",
    "walkthrough": [{"path": "app.py", "change": "New avg function."}],
    "risks": [],
    "findings": [
        {
            "path": "app.py",
            "line": 2,
            "severity": "must_fix",
            "title": "Crash on empty list",
            "problem": "use.py calls avg([]), which divides by zero.",
            "fix": "Return 0 when empty.",
            "if_skipped": "The page crashes.",
            "confidence": 0.9,
        }
    ],
}


async def test_agent_uses_tools_then_returns_review():
    model = ScriptedChatModel(
        script=[
            call("callers", {"function_name": "avg"}, 1),
            call("Review", REVIEW, 2),
        ]
    )
    with Workspace(make_tarball(FILES)) as ws:
        meter = Meter()
        review = await agent_review(model, make_tools(ws), "review this", [meter])
    assert review.findings[0].title == "Crash on empty list"
    assert (meter.input_tokens, meter.output_tokens) == (200, 20)
    tool_result = model.seen[1][-1]
    assert tool_result.content == "use.py:1 in <module>"
