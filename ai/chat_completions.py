from collections.abc import Sequence
from dataclasses import dataclass, field

import httpx

from .contracts import ChatError, ChatReply, Message
from .responses import response_content


@dataclass(frozen=True)
class ChatCompletionsClient:
    base_url: str
    model: str
    api_key: str = field(repr=False)

    def complete(self, messages: Sequence[Message]) -> ChatReply:
        try:
            response = httpx.post(
                f"{self.base_url.rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={"model": self.model, "messages": list(messages)},
                timeout=httpx.Timeout(60, connect=5),
            )
        except httpx.RequestError as error:
            raise ChatError("Не удалось подключиться к ИИ-сервису.") from error

        if not response.is_success:
            raise ChatError(f"ИИ-сервис вернул HTTP {response.status_code}.", response.text)

        return ChatReply(content=response_content(response.text), raw_response=response.text)
