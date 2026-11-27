from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, Protocol, TypedDict


class Message(TypedDict):
    role: Literal["system", "user", "assistant"]
    content: str


@dataclass(frozen=True)
class ChatReply:
    content: str
    raw_response: str


class ChatError(Exception):
    def __init__(self, message: str, raw_response: str | None = None):
        super().__init__(message)
        self.raw_response = raw_response


class ChatClient(Protocol):
    def complete(
        self, messages: Sequence[Message], *, response_format: dict | None = None
    ) -> ChatReply: ...
