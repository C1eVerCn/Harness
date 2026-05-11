"""Minimax API Client."""

import json
from dataclasses import dataclass
from typing import Any

import httpx

from ..core.exceptions import LLMError


@dataclass
class MinimaxConfig:
    """Minimax API configuration."""

    api_key: str = ""  # TODO: Set via environment or config
    base_url: str = "https://api.minimax.chat/v1"
    model: str = "Minimax-Text-01"
    timeout: float = 30.0
    max_retries: int = 3


class MinimaxClient:
    """
    Minimax API client for text generation.

    Supports:
    - Text completion
    - Structured output
    - Streaming (future)
    """

    def __init__(self, config: MinimaxConfig | None = None):
        self._config = config or MinimaxConfig()
        self._client = httpx.AsyncClient(timeout=self._config.timeout)

    async def complete(
        self,
        prompt: str,
        system_prompt: str | None = None,
        temperature: float = 0.7,
        max_tokens: int = 1024,
    ) -> str:
        """
        Generate text completion.

        Args:
            prompt: User prompt
            system_prompt: Optional system prompt
            temperature: Sampling temperature
            max_tokens: Maximum tokens to generate

        Returns:
            Generated text

        Raises:
            LLMError: If API call fails
        """
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        payload = {
            "model": self._config.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }

        headers = {
            "Authorization": f"Bearer {self._config.api_key}",
            "Content-Type": "application/json",
        }

        try:
            response = await self._client.post(
                f"{self._config.base_url}/chat/completions",
                headers=headers,
                json=payload,
            )
            response.raise_for_status()
            data = response.json()

            if "choices" not in data or not data["choices"]:
                raise LLMError("Invalid response from Minimax API: no choices")

            return data["choices"][0]["message"]["content"]

        except httpx.HTTPStatusError as e:
            raise LLMError(f"Minimax API HTTP error: {e.response.status_code}") from e
        except httpx.RequestError as e:
            raise LLMError(f"Minimax API request failed: {e}") from e
        except (KeyError, json.JSONDecodeError) as e:
            raise LLMError(f"Invalid response format from Minimax API: {e}") from e

    async def complete_structured(
        self,
        prompt: str,
        response_format: dict[str, Any],
        system_prompt: str | None = None,
    ) -> dict[str, Any]:
        """
        Generate structured JSON output.

        Args:
            prompt: User prompt
            response_format: Expected response schema
            system_prompt: Optional system prompt

        Returns:
            Parsed JSON response

        Raises:
            LLMError: If API call fails or response is invalid
        """
        import json

        format_str = json.dumps(response_format)

        system = system_prompt or ""
        system += f"\n\nRespond with valid JSON matching this schema: {format_str}"

        response_text = await self.complete(prompt, system_prompt=system)

        try:
            return json.loads(response_text)
        except json.JSONDecodeError as e:
            raise LLMError(f"Failed to parse structured response as JSON: {e}") from e

    async def close(self) -> None:
        """Close the HTTP client."""
        await self._client.aclose()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        import asyncio
        try:
            asyncio.create_task(self.close())
        except RuntimeError:
            pass
