# 目录：public/my-agent-flow-v2/labs/；文件：public/my-agent-flow-v2/labs/lab00.py
"""A message and a deterministic model boundary."""
from dataclasses import dataclass
from typing import Literal

Role = Literal["system", "user", "assistant"]


@dataclass(frozen=True)
class Message:
    role: Role
    text: str


def reply(messages: list[Message]) -> Message:
    for message in reversed(messages):
        if message.role == "user":
            return Message("assistant", f"Received: {message.text}")
    raise ValueError("a user message is required")


if __name__ == "__main__":
    result = reply([
        Message("user", "旧问题"),
        Message("assistant", "旧答复"),
        Message("user", "release"),
        Message("assistant", "旧回复"),
    ])
    assert result == Message("assistant", "Received: release")
    for missing in ([], [Message("system", "release")]):
        try:
            reply(missing)
        except ValueError as error:
            assert str(error) == "a user message is required"
        else:
            raise AssertionError("没有用户消息，不应产生回复")
    print("OK 00: user -> deterministic reply -> assistant")
