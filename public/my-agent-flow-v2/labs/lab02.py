# 目录：public/my-agent-flow-v2/labs/；文件：public/my-agent-flow-v2/labs/lab02.py
"""Keep complete historical turns under a teaching character budget."""
from lab00 import Message

Turn = tuple[Message, Message]


def pack(system: str, turns: list[Turn], question: str, limit: int) -> list[Message]:
    remaining = limit - len(system) - len(question)
    if remaining < 0:
        raise ValueError("required messages exceed budget")
    retained = []
    for user, assistant in reversed(turns):
        size = len(user.text) + len(assistant.text)
        if size > remaining:
            break
        retained.append((user, assistant))
        remaining -= size
    history = [message for turn in reversed(retained) for message in turn]
    return [Message("system", system), *history, Message("user", question)]


if __name__ == "__main__":
    turns = [
        (Message("user", "old question"), Message("assistant", "old answer")),
        (Message("user", "run?"), Message("assistant", "yes")),
    ]
    messages = pack("help", turns, "release", limit=18)
    assert [message.text for message in messages] == ["help", "run?", "yes", "release"]
    try:
        pack("help", turns, "release", limit=10)
    except ValueError:
        pass
    else:
        raise AssertionError("required messages cannot be silently discarded")
    print("OK 02: whole-turn trimming and required-message budget")
