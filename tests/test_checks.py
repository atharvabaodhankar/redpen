"""redpen's line in the PR's list of checks."""

import pytest

from redpen.schema import Finding, Review
from redpen.store import MemoryStore
from tests.fakes import FakeBot, FakeGitHub, FakeModel, pr_payload
from tests.test_incremental import PR_DIFF, PUSH_DIFF, push_payload


def finding(path="a.py", severity="must_fix", title="Breaks"):
    return Finding(
        path=path,
        line=2,
        severity=severity,
        title=title,
        problem="p",
        fix="f",
        if_skipped="s",
        confidence=0.9,
    )


def review(*findings):
    return Review(summary="Sums.", walkthrough=[], risks=[], findings=list(findings))


@pytest.mark.parametrize(
    ("findings", "settings", "conclusion", "title"),
    [
        ([], {}, "success", "Nothing to fix"),
        ([finding(severity="should_fix")], {}, "success", "Safe to merge, 1 improvement suggested"),
        ([finding()], {}, "failure", "1 to fix before merging"),
        ([finding()], {"fail_check": False}, "neutral", "1 to fix before merging"),
    ],
)
async def test_check_says_how_the_review_went(findings, settings, conclusion, title):
    store = MemoryStore(allowlist=["o"])
    await store.update_config(review=settings)
    gh = FakeGitHub(diff=PR_DIFF)
    await FakeBot(gh, FakeModel(review(*findings)), store).handle("pull_request", pr_payload())
    [check] = gh.checks
    assert (check["sha"], check["conclusion"], check["title"]) == ("abc123", conclusion, title)
    assert check["url"].endswith("/o/r/pull/1#issuecomment-1")
    assert ("`a.py:2`" in check["summary"]) is bool(findings)


async def test_check_does_not_spin_forever_when_a_review_fails():
    gh = FakeGitHub(diff=PR_DIFF)
    await FakeBot(gh, FakeModel(None)).handle("pull_request", pr_payload())
    assert (gh.checks[0]["conclusion"], gh.checks[0]["title"]) == ("neutral", "Could not finish")


async def push(store, push_diff, *findings, pr_diff=PR_DIFF):
    """Push to the PR and return GitHub as it looks afterwards."""
    gh = FakeGitHub(diff=pr_diff)
    gh.push_diff = push_diff
    bot = FakeBot(gh, FakeModel(review(*findings)), store, public_url="https://redpen.example")
    await bot.handle("pull_request", push_payload())
    return gh


async def test_an_unrelated_push_does_not_hide_what_is_still_open():
    store = MemoryStore(allowlist=["o"])
    first = FakeBot(FakeGitHub(diff=PR_DIFF), FakeModel(review(finding("a.py"))), store)
    await first.handle("pull_request", pr_payload())

    gh = await push(store, PUSH_DIFF)  # touches only b.py
    assert gh.checks[0]["conclusion"] == "failure"
    assert gh.checks[0]["title"] == "1 still to fix from an earlier review"
    assert "must=1" in gh.summaries[0] and "Still to fix from an earlier review" in gh.summaries[0]

    gh = await push(store, PUSH_DIFF, finding("b.py"))  # still remembered one push later
    assert gh.checks[0]["title"] == "1 to fix before merging, 1 still open from before"

    gh = await push(store, PUSH_DIFF, finding("a.py"))  # found again: counted once
    assert gh.checks[0]["title"] == "1 to fix before merging"

    gh = await push(store, PUSH_DIFF.replace("b.py", "uv.lock"))  # nothing redpen reads
    assert gh.comments == [] and gh.checks[0]["conclusion"] == "failure"

    gh = await push(store, PUSH_DIFF.replace("b.py", "a.py"))  # a.py was read again and is fine
    assert gh.checks[0]["conclusion"] == "success"


async def test_findings_in_a_file_that_left_the_pr_are_dropped():
    store = MemoryStore(allowlist=["o"])
    first = FakeBot(FakeGitHub(diff=PR_DIFF), FakeModel(review(finding("a.py"))), store)
    await first.handle("pull_request", pr_payload())
    gh = await push(store, PUSH_DIFF, pr_diff=PUSH_DIFF)  # the PR no longer has a.py
    assert gh.checks[0]["conclusion"] == "success"


@pytest.mark.parametrize(("permission", "reviews"), [("write", 1), ("read", 0)])
@pytest.mark.parametrize("event", ["check_run", "check_suite"])
async def test_rerun_button_reviews_again(event, permission, reviews):
    gh = FakeGitHub(diff=PR_DIFF, permission=permission)
    bot = FakeBot(gh, FakeModel(review()))
    await bot.store.set_pr_paused("o/r", 1, True)
    base = {k: v for k, v in pr_payload().items() if k != "pull_request"}
    for action in ("requested", "rerequested"):  # GitHub sends "requested" on every push
        await bot.handle(
            event, base | {"action": action, event: {"pull_requests": [{"number": 1}]}}
        )
    assert len(gh.summaries) == reviews
