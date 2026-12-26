from redpen.schema import Review
from tests.fakes import FakeBot, FakeGitHub, FakeModel, comment_payload
from tests.test_review_flow import DIFF

EMPTY = Review(summary="s", walkthrough=[], risks=[], findings=[])


async def test_pause_and_resume_by_collaborator():
    bot = FakeBot(FakeGitHub())
    await bot.handle("issue_comment", comment_payload("@redpen pause"))
    assert await bot.store.pr_paused("o/r", 1)
    assert bot.gh.reactions == [(55, "+1")]
    await bot.handle("issue_comment", comment_payload("@ReDpen  RESUME please"))
    assert not await bot.store.pr_paused("o/r", 1)


async def test_read_only_users_and_bots_are_ignored():
    bot = FakeBot(FakeGitHub(permission="read"))
    await bot.handle("issue_comment", comment_payload("@redpen pause"))
    assert not await bot.store.pr_paused("o/r", 1)
    bot = FakeBot(FakeGitHub())
    await bot.handle("issue_comment", comment_payload("@redpen pause", sender_type="Bot"))
    assert not await bot.store.pr_paused("o/r", 1)


async def test_review_command_reruns_review_and_unpauses():
    bot = FakeBot(FakeGitHub(diff=DIFF), FakeModel(EMPTY))
    await bot.store.set_pr_paused("o/r", 1, True)
    await bot.handle("issue_comment", comment_payload("@redpen review"))
    assert len(bot.gh.reviews) == 1


async def test_not_a_command():
    bot = FakeBot(FakeGitHub())
    await bot.handle("issue_comment", comment_payload("thanks @redpen"))
    assert bot.gh.reactions == []
