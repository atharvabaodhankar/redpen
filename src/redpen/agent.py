"""The review agent: a LangGraph tool loop that ends in a structured Review."""

from langchain.agents import create_agent
from langchain.agents.structured_output import ToolStrategy
from langchain_core.language_models import BaseChatModel

from redpen.prompts import AGENT_GUIDE, SYSTEM
from redpen.schema import Review

MAX_STEPS = 24  # each step is one model call or one tool run; caps cost per review


async def agent_review(model: BaseChatModel, tools: list, prompt: str, callbacks=()) -> Review:
    """Raises langgraph's GraphRecursionError when the step limit is hit."""
    agent = create_agent(
        model, tools, system_prompt=SYSTEM + AGENT_GUIDE, response_format=ToolStrategy(Review)
    )
    result = await agent.ainvoke(
        {"messages": [("user", prompt)]},
        config={"recursion_limit": MAX_STEPS, "callbacks": list(callbacks)},
    )
    return result["structured_response"]
