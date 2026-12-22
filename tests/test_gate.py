import pytest

from redpen.schema import Review
from redpen.store import MemoryStore
from tests.fakes import FakeBot, FakeGitHub, FakeModel, pr_payload
from tests.test_review_flow import DIFF

EMPTY = Review(summary="s", walkthrough=[], risks=[], findings=[])


def make(store=None, files=None, **settings):
    gh = FakeGitHub(diff=DIFF, files=files)
    return FakeBot(gh, FakeModel(EMPTY), store, **settings), gh


@pytest.mark.parametrize(
    "store",
    [MemoryStore(allowlist=[]), MemoryStore(allowlist=["someone-else"])],
)
async def test_owner_not_allowlisted_is_skipped(store):
    bot, gh = make(store)
    await bot.handle("pull_request", pr_payload())
    assert gh.summaries == []


async def test_global_pause_and_pr_pause():
    store = MemoryStore(allowlist=["o"])
    bot, gh = make(store)
    await store.update_config(paused=True)
    await bot.handle("pull_request", pr_payload())
    await store.update_config(paused=False)
    await store.set_pr_paused("o/r", 1, True)
    await bot.handle("pull_request", pr_payload())
    assert gh.summaries == []


async def test_drafts_skipped_unless_config_says_otherwise():
    bot, gh = make()
    await bot.handle("pull_request", pr_payload(draft=True))
    assert gh.summaries == []
    bot, gh = make(files={".redpen.yml": "skip_drafts: false"})
    await bot.handle("pull_request", pr_payload(draft=True))
    assert len(gh.summaries) == 1


async def test_repo_disabled_by_config():
    bot, gh = make(files={".redpen.yml": "enabled: false"})
    await bot.handle("pull_request", pr_payload())
    assert gh.summaries == []


async def test_ignored_files_are_not_sent_to_model():
    bot, gh = make(files={".redpen.yml": "ignore: ['app.py']"})
    await bot.handle("pull_request", pr_payload())
    assert gh.summaries == [] and bot.fake_model.prompts == []


async def test_spend_recorded_and_cap_enforced():
    store = MemoryStore(allowlist=["o"], default_cap_usd=0.01)
    bot, gh = make(store, usd_per_1k_input_tokens=0.01, usd_per_1k_output_tokens=0.05)
    await bot.handle("pull_request", pr_payload())
    assert await store.spent_usd("o") == pytest.approx(0.02)  # 1000 in, 200 out
    assert store.reviews[0]["repo"] == "o/r"

    await bot.handle("pull_request", pr_payload(number=2))
    assert len(gh.summaries) == 1
    assert "budget" in gh.comments[-1][2]


async def test_outside_authors_reviewed_only_when_a_collaborator_asks():
    from tests.fakes import comment_payload

    bot, gh = make()
    await bot.handle("pull_request", pr_payload(association="CONTRIBUTOR"))
    assert gh.summaries == []
    gh.pull = lambda repo, n: _pr(pr_payload(association="NONE")["pull_request"])
    await bot.handle("issue_comment", comment_payload("@redpen review"))
    assert len(gh.summaries) == 1


async def _pr(pr):
    return pr
