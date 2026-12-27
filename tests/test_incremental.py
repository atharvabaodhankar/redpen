from redpen.schema import Review
from tests.fakes import FakeBot, FakeGitHub, FakeModel, pr_payload

PR_DIFF = """\
diff --git a/a.py b/a.py
--- a/a.py
+++ b/a.py
@@ -1,1 +1,2 @@
 x = 1
+y = 2
diff --git a/b.py b/b.py
--- a/b.py
+++ b/b.py
@@ -1,1 +1,2 @@
 z = 1
+w = 2
"""

PUSH_DIFF = """\
diff --git a/b.py b/b.py
--- a/b.py
+++ b/b.py
@@ -1,1 +1,2 @@
 z = 1
+w = 2
"""

EMPTY = Review(summary="s", walkthrough=[], risks=[], findings=[])


def push_payload():
    return pr_payload(action="synchronize") | {"before": "old", "after": "new"}


async def test_push_reviews_only_pushed_files():
    gh = FakeGitHub(diff=PR_DIFF)
    gh.push_diff = PUSH_DIFF
    bot = FakeBot(gh, FakeModel(EMPTY))
    await bot.handle("pull_request", push_payload())
    prompt = bot.fake_model.prompts[0][1][1]
    assert "### b.py" in prompt and "### a.py" not in prompt


async def test_force_push_falls_back_to_full_diff():
    gh = FakeGitHub(diff=PR_DIFF)  # push_diff None -> compare 404s
    bot = FakeBot(gh, FakeModel(EMPTY))
    await bot.handle("pull_request", push_payload())
    prompt = bot.fake_model.prompts[0][1][1]
    assert "### a.py" in prompt and "### b.py" in prompt
