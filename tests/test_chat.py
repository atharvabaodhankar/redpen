from redpen.chat import ChatReply
from tests.fakes import FakeBot, FakeGitHub, FakeModel, comment_payload, review_reply_payload

ROOT = {
    "id": 100,
    "user": {"login": "redpen[bot]"},
    "path": "app.py",
    "diff_hunk": "@@ -1 +1 @@\n+return total / len(xs)",
    "body": "Crash on empty list",
}


def reply_thread():
    return [
        ROOT,
        {
            "id": 101,
            "in_reply_to_id": 100,
            "user": {"login": "alice"},
            "body": "xs is never empty, the form validates it",
        },
    ]


async def test_question_in_conversation_gets_answer():
    gh = FakeGitHub(diff="diff --git a/app.py b/app.py")
    bot = FakeBot(gh, FakeModel(ChatReply(reply="It splits the average.")))
    await bot.handle("issue_comment", comment_payload("@redpen what does this PR change?"))
    assert gh.comments[-1][2] == "It splits the average."
    assert "what does this PR change?" in bot.fake_model.prompts[0][1][1]


async def test_strangers_cannot_chat():
    for association in ("NONE", "CONTRIBUTOR", "FIRST_TIME_CONTRIBUTOR"):
        gh = FakeGitHub(permission="read")
        bot = FakeBot(gh, FakeModel(ChatReply(reply="x")))
        await bot.handle("issue_comment", comment_payload("@redpen hi", association=association))
        await bot.handle(
            "pull_request_review_comment", review_reply_payload("hm", association=association)
        )
        assert gh.comments == [] and gh.replies == [] and bot.fake_model.prompts == []


async def test_pushback_in_thread_is_answered_and_remembered():
    gh = FakeGitHub()
    gh.thread = reply_thread()
    reply = ChatReply(reply="Fair point, thanks.", remember="xs is validated by the form")
    bot = FakeBot(gh, FakeModel(reply))
    await bot.handle("pull_request_review_comment", review_reply_payload("xs is never empty"))
    [(root_id, text)] = gh.replies
    assert root_id == 100 and "Fair point" in text and "Noted" in text
    assert await bot.store.memories("o/r") == ["xs is validated by the form"]
    assert "@redpen[bot]: Crash on empty list" in bot.fake_model.prompts[0][1][1]


async def test_read_only_collaborator_is_answered_but_not_remembered():
    gh = FakeGitHub(permission="read")
    gh.thread = reply_thread()
    bot = FakeBot(gh, FakeModel(ChatReply(reply="ok", remember="rule")))
    await bot.handle("pull_request_review_comment", review_reply_payload("hm"))
    assert gh.replies and await bot.store.memories("o/r") == []


async def test_ignores_threads_redpen_did_not_start():
    gh = FakeGitHub()
    gh.thread = [ROOT | {"user": {"login": "bob"}}]
    bot = FakeBot(gh, FakeModel(ChatReply(reply="x")))
    await bot.handle("pull_request_review_comment", review_reply_payload("hm"))
    assert gh.replies == []
