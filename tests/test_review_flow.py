from redpen.schema import Finding, Review
from tests.fakes import FakeBot, FakeGitHub, FakeModel, pr_payload

DIFF = """\
diff --git a/app.py b/app.py
--- a/app.py
+++ b/app.py
@@ -1,2 +1,3 @@
 def avg(xs):
-    return sum(xs) / len(xs)
+    total = sum(xs)
+    return total / len(xs)
"""


def review_with(*findings):
    return Review(summary="Splits the average.", walkthrough=[], risks=[], findings=list(findings))


async def test_review_posts_inline_comment_and_summary():
    f = Finding(
        path="app.py",
        line=3,
        severity="must_fix",
        title="Crash on empty list",
        problem="avg([]) divides by zero",
        fix="Return 0 for an empty list",
        if_skipped="The page errors",
        suggestion="    return total / len(xs) if xs else 0",
        confidence=0.95,
    )
    gh = FakeGitHub(diff=DIFF)
    model = FakeModel(review_with(f))
    bot = FakeBot(gh, model, public_url="https://redpen.example")
    await bot.handle("pull_request", pr_payload())

    [posted] = gh.reviews
    assert posted["commit_id"] == "abc123"
    assert posted["comments"][0]["line"] == 3
    assert "#issuecomment-1" in posted["body"]
    [(_, _, working)] = gh.comments
    assert "working.svg" in working and "sha=abc123&files=1&lines=2" in working
    [summary] = gh.summaries
    assert "Crash on empty list" in summary and "/card.svg" in summary
    assert "+    total = sum(xs)" in model.prompts[0][1][1]


async def test_empty_diff_posts_nothing():
    gh = FakeGitHub(diff="")
    await FakeBot(gh, FakeModel(review_with())).handle("pull_request", pr_payload())
    assert gh.reviews == [] and gh.comments == []


async def test_clean_review_only_updates_the_working_comment():
    gh = FakeGitHub(diff=DIFF)
    await FakeBot(gh, FakeModel(review_with())).handle("pull_request", pr_payload())
    assert gh.reviews == [] and "Nothing to fix" in gh.summaries[0]


async def test_failed_review_replaces_the_working_card():
    gh = FakeGitHub(diff=DIFF)
    await FakeBot(gh, FakeModel(None)).handle("pull_request", pr_payload())  # no valid review
    [body] = gh.summaries
    assert "could not finish" in body and "`@redpen review`" in body
