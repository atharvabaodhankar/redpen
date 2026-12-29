"""The review agent: a LangGraph tool loop that ends in a structured Review."""

from langchain.agents import create_agent
from langchain.agents.structured_output import ToolStrategy
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage

from redpen.prompts import AGENT_GUIDE, SYSTEM
from redpen.schema import Review

MAX_STEPS = 24  # each step is one model call or one tool run; caps cost per review


async def agent_review(model: BaseChatModel, tools: list, prompt: str) -> tuple[Review, dict]:
    agent = create_agent(
        model, tools, system_prompt=SYSTEM + AGENT_GUIDE, response_format=ToolStrategy(Review)
    )
    result = await agent.ainvoke(
        {"messages": [("user", prompt)]}, config={"recursion_limit": MAX_STEPS}
    )
    usage = {"input_tokens": 0, "output_tokens": 0}
    for m in result["messages"]:
        if isinstance(m, AIMessage) and m.usage_metadata:
            usage["input_tokens"] += m.usage_metadata["input_tokens"]
            usage["output_tokens"] += m.usage_metadata["output_tokens"]
    return result["structured_response"], usage
