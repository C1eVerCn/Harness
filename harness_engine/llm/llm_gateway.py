"""LLM Gateway - Unified interface for LLM operations."""

from dataclasses import dataclass
from typing import Any

from .minimax_client import MinimaxClient, MinimaxConfig
from .ollama_client import LLMClient, LLMConfig


@dataclass
class LLMResponse:
    """Standardized LLM response."""

    content: str
    model: str
    usage: dict[str, int]
    finish_reason: str


class LLMGateway:
    """
    Unified gateway for LLM operations.

    Supports both local (Ollama) and cloud (Minimax, DeepSeek, OpenAI-compatible) backends.

    Usage:
        # Local Ollama
        gw = LLMGateway(client=LLMClient(LLMConfig.ollama("qwen2.5:14b")))

        # Cloud DeepSeek
        gw = LLMGateway(client=LLMClient(LLMConfig.deepseek("sk-xxx")))

        # Legacy Minimax (backwards compatible)
        gw = LLMGateway(config=MinimaxConfig(api_key="..."))
    """

    def __init__(
        self,
        config: MinimaxConfig | None = None,
        client: LLMClient | None = None,
    ):
        if client is not None:
            self._client = client
        else:
            self._client = MinimaxClient(config or MinimaxConfig())

    @property
    def model(self) -> str:
        if isinstance(self._client, LLMClient):
            return self._client.model
        return self._client._config.model

    async def classify_intent(
        self,
        text: str,
        intents: list[str],
    ) -> tuple[str, float]:
        intent_list = "\n".join(f"- {i}" for i in intents)
        prompt = f"""Classify the user input into one of these intents:

{intent_list}

User input: {text}

Respond with ONLY the intent name and a confidence score (0-1), format:
intent: <name>
confidence: <score>"""

        response = await self._client.complete(prompt)

        lines = response.strip().split("\n")
        intent = intents[0]
        confidence = 0.5

        for line in lines:
            if line.startswith("intent:"):
                intent = line.replace("intent:", "").strip()
            elif line.startswith("confidence:"):
                try:
                    confidence = float(line.replace("confidence:", "").strip())
                except ValueError:
                    pass

        return intent, confidence

    async def disambiguate_entity(
        self,
        entity_mention: str,
        candidates: list[dict[str, Any]],
    ) -> dict[str, Any] | None:
        if not candidates:
            return None

        if len(candidates) == 1:
            return candidates[0]

        candidate_str = "\n".join(
            f"- {c['id']}: {c['name']} ({c.get('description', '')})"
            for c in candidates
        )

        prompt = f"""Select the best match for entity mention "{entity_mention}" from candidates:

{candidate_str}

Respond with ONLY the entity ID."""

        response = await self._client.complete(prompt)
        selected_id = response.strip()

        for candidate in candidates:
            if candidate["id"] == selected_id:
                return candidate

        return None

    async def generate_response(
        self,
        prompt: str,
        system_prompt: str | None = None,
        temperature: float = 0.7,
    ) -> LLMResponse:
        content = await self._client.complete(
            prompt,
            system_prompt=system_prompt,
            temperature=temperature,
        )

        return LLMResponse(
            content=content,
            model=self.model,
            usage={"prompt_tokens": 0, "completion_tokens": 0},
            finish_reason="stop",
        )

    async def complete(
        self,
        prompt: str,
        system_prompt: str | None = None,
        temperature: float = 0.3,
        max_tokens: int = 4096,
    ) -> str:
        """Direct completion, delegated to the underlying client."""
        return await self._client.complete(
            prompt,
            system_prompt=system_prompt,
            temperature=temperature,
            max_tokens=max_tokens,
        )

    async def close(self) -> None:
        await self._client.close()
