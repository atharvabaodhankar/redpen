from pydantic import BaseModel, Field

CHAT_SYSTEM = """\
You are redpen, the code reviewer on this pull request, answering someone in a comment \
thread. Be direct, friendly and brief: a few short sentences, plain words, code only when \
it helps. Use the code shown; say so when you cannot tell from it.

If the person pushes back on one of your findings, judge it honestly. If they are right \
(the case cannot happen, it is intended, or the team prefers it), say so plainly and \
thank them. If they are wrong, explain the concrete case once, kindly.

Set `remember` only when they state a lasting fact or team preference that should change \
future reviews in this repository (for example "inputs to parse_amount are always \
validated upstream"). Write it as one short rule. Otherwise leave it null.
"""


class ChatReply(BaseModel):
    reply: str = Field(description="Your answer, in GitHub markdown")
    remember: str | None = Field(
        None, description="A lasting rule for future reviews in this repo, or null"
    )


def chat_prompt(question: str, thread: list[tuple[str, str]], code: str, memories: list[str]):
    parts = []
    if memories:
        parts.append(
            "What this team has told you before:\n" + "\n".join(f"- {m}" for m in memories)
        )
    if code:
        parts.append(f"Code under discussion:\n{code}")
    if thread:
        parts.append("Thread so far:\n" + "\n\n".join(f"@{who}: {text}" for who, text in thread))
    parts.append(f"New message to answer:\n{question}")
    return "\n\n".join(parts)


async def answer(model, question, thread, code, memories) -> tuple[ChatReply, dict]:
    out = await model.with_structured_output(ChatReply, include_raw=True).ainvoke(
        [("system", CHAT_SYSTEM), ("user", chat_prompt(question, thread, code, memories))]
    )
    if out["parsed"] is None:
        raise ValueError(f"model returned no valid reply: {out.get('parsing_error')}")
    return out["parsed"], getattr(out["raw"], "usage_metadata", None) or {}
