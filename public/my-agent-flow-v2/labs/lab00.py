"""A message and a deterministic model boundary."""
from dataclasses import dataclass
from typing import Literal

Role = Literal["system", "user", "assistant"]


@dataclass(frozen=True)
class Message:
    role: Role
    text: str


def reply(messages: list[Message]) -> Message:
    user_messages = [message.text for message in messages if message.role == "user"]
    if not user_messages:
        raise ValueError("a user message is required")
    return Message("assistant", f"Received: {user_messages[-1]}")


if __name__ == "__main__":
    result = reply([Message("system", "Use a fixed response."), Message("user", "release")])
    assert result == Message("assistant", "Received: release")
    print("OK 00: user -> model -> assistant")
