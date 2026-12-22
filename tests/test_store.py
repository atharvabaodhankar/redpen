from redpen.store import MemoryStore


async def test_spend_adds_up_per_owner():
    s = MemoryStore(default_cap_usd=2.0)
    await s.add_spend("alice", 0.5)
    await s.add_spend("alice", 0.25)
    assert await s.spent_usd("alice") == 0.75
    assert await s.spent_usd("bob") == 0.0
    assert await s.cap_usd("alice") == 2.0
    await s.set_cap("alice", 5)
    assert await s.cap_usd("alice") == 5


async def test_pr_pause_toggles():
    s = MemoryStore()
    await s.set_pr_paused("o/r", 1, True)
    assert await s.pr_paused("o/r", 1) and not await s.pr_paused("o/r", 2)
    await s.set_pr_paused("o/r", 1, False)
    assert not await s.pr_paused("o/r", 1)


async def test_recent_reviews_are_newest_first_and_within_the_limit():
    s = MemoryStore()
    for at in (10, 30, 20):
        await s.start_review({"repo": "o/r", "number": at, "at": at})
    assert [r["number"] for r in await s.recent_reviews()] == [30, 20, 10]
    assert [r["number"] for r in await s.recent_reviews(1, since=15)] == [30]
