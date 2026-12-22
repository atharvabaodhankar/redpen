from tests.fakes import FakeBot, FakeGitHub, pr_payload
from tests.scripted_model import ScriptedChatModel, call
from tests.test_agent import REVIEW

DIFF = """\
diff --git a/app.py b/app.py
new file mode 100644
--- /dev/null
+++ b/app.py
@@ -0,0 +1,2 @@
+def avg(xs):
+    return sum(xs) / len(xs)
"""


async def test_full_agent_review_posts_findings():
    gh = FakeGitHub(diff=DIFF)
    gh.repo_files = {
        "app.py": "def avg(xs):\n    return sum(xs) / len(xs)\n",
        "use.py": "avg([])\n",
    }
    model = ScriptedChatModel(
        script=[call("callers", {"function_name": "avg"}), call("Review", REVIEW, 1)]
    )
    bot = FakeBot(gh, model)
    await bot.handle("pull_request", pr_payload())

    first_prompt = model.seen[0][-1].content
    assert "avg (app.py:1-2)" in first_prompt  # changed functions found with Tree-sitter
    [posted] = gh.reviews
    assert posted["comments"][0]["path"] == "app.py" and posted["comments"][0]["line"] == 2
    assert bot.store.reviews[0]["must_fix"] == 1


async def test_agent_that_never_finishes_falls_back_and_is_still_charged():
    from redpen.store import MemoryStore

    gh = FakeGitHub(diff=DIFF)
    gh.repo_files = {"app.py": "def avg(xs):\n    return 1\n"}
    # 12 calls exhaust the agent's step limit; the next answer serves the diff-only fallback.
    script = [call("list_dir", {}, i) for i in range(12)] + [call("Review", REVIEW, 99)]
    store = MemoryStore(allowlist=["o"])
    bot = FakeBot(gh, ScriptedChatModel(script=script), store, usd_per_1k_input_tokens=1.0)
    await bot.handle("pull_request", pr_payload())
    assert len(gh.summaries) == 1  # the fallback posted a review
    assert await store.spent_usd("o") == 1.3  # 13 model calls x 100 input tokens, all charged
