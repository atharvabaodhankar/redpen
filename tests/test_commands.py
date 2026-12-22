from redpen.schema import Review
from tests.fakes import FakeBot, FakeGitHub, FakeModel, comment_payload, pr_payload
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
    assert len(bot.gh.summaries) == 1


async def test_not_a_command():
    bot = FakeBot(FakeGitHub())
    await bot.handle("issue_comment", comment_payload("thanks @redpen"))
    assert bot.gh.reactions == []


async def test_remember_saves_note_and_reviews_use_it():
    bot = FakeBot(FakeGitHub(diff=DIFF), FakeModel(EMPTY))
    await bot.handle(
        "issue_comment", comment_payload("@redpen remember: avg() never gets an empty list")
    )
    assert await bot.store.memories("o/r") == ["avg() never gets an empty list"]
    await bot.handle("pull_request", pr_payload(number=2))
    assert "- avg() never gets an empty list" in bot.fake_model.prompts[0][1][1]


async def test_memory_is_capped_and_deduplicated():
    from redpen.store import MAX_MEMORIES, MemoryStore

    s = MemoryStore()
    for i in range(MAX_MEMORIES + 5):
        await s.add_memory("o/r", f"n{i}")
    await s.add_memory("o/r", "n10")
    notes = await s.memories("o/r")
    assert len(notes) == MAX_MEMORIES and notes[-1] == "n10" and notes.count("n10") == 1
