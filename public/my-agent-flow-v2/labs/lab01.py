# 目录：public/my-agent-flow-v2/labs/；文件：public/my-agent-flow-v2/labs/lab01.py
"""The application executes the tool and returns a result with the same ID."""
from collections.abc import Callable
from dataclasses import dataclass

from lab00 import Message


@dataclass(frozen=True)
class Call:
    id: str
    name: str
    argument: str


@dataclass(frozen=True)
class Result:
    call_id: str
    content: str


def plan(messages: list[Message], observation: Result | None) -> Call | Message:
    if observation is None:
        return Call("c1", "read_note", messages[-1].text)
    return Message("assistant", f"[{observation.call_id}] {observation.content}")


def run_agent(
    messages: list[Message],
    tools: dict[str, Callable[[str], str]],
    *,
    max_calls: int = 2,
) -> Message:
    observation = None
    for calls_used in range(max_calls + 1):
        decision = plan(messages, observation)
        if isinstance(decision, Message):
            return decision
        if calls_used == max_calls:
            raise RuntimeError("tool budget exhausted")
        tool = tools.get(decision.name)
        content = tool(decision.argument) if tool else "ERROR: unknown tool"
        observation = Result(decision.id, content)
    raise RuntimeError("agent did not finish")


if __name__ == "__main__":
    question = [Message("user", "release")]
    assert run_agent(question, {"read_note": lambda key: f"note for {key}"}).text == (
        "[c1] note for release"
    )
    assert "unknown tool" in run_agent(question, {}).text
    try:
        run_agent(question, {}, max_calls=0)
    except RuntimeError as error:
        assert str(error) == "tool budget exhausted"
    else:
        raise AssertionError("an exhausted budget must stop execution")
    print("OK 01: tool result, unknown tool, call limit")
