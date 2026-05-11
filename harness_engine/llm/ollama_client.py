"""Universal LLM client supporting both local Ollama and cloud OpenAI-compatible APIs."""

import json
from dataclasses import dataclass
from typing import Any

import httpx

from ..core.exceptions import LLMError


@dataclass
class LLMConfig:
    """Universal LLM configuration for local or cloud providers."""

    base_url: str = "http://localhost:11434/v1"
    api_key: str = "ollama"  # Ollama ignores this, cloud APIs require it
    model: str = "qwen2.5:14b"
    timeout: float = 120.0
    max_retries: int = 2

    @classmethod
    def ollama(cls, model: str = "qwen2.5:14b") -> "LLMConfig":
        return cls(base_url="http://localhost:11434/v1", api_key="ollama", model=model)

    @classmethod
    def deepseek(cls, api_key: str, model: str = "deepseek-chat") -> "LLMConfig":
        return cls(base_url="https://api.deepseek.com/v1", api_key=api_key, model=model, timeout=60.0)

    @classmethod
    def openai_compatible(cls, base_url: str, api_key: str, model: str) -> "LLMConfig":
        return cls(base_url=base_url, api_key=api_key, model=model, timeout=60.0)


class LLMClient:
    """
    Universal LLM client for OpenAI-compatible APIs.

    Works with:
    - Ollama (local): http://localhost:11434/v1, no real API key needed
    - DeepSeek: https://api.deepseek.com/v1
    - Any OpenAI-compatible endpoint
    """

    def __init__(self, config: LLMConfig | None = None):
        self._config = config or LLMConfig()
        self._client = httpx.AsyncClient(timeout=self._config.timeout)

    @property
    def model(self) -> str:
        return self._config.model

    async def complete(
        self,
        prompt: str,
        system_prompt: str | None = None,
        temperature: float = 0.3,
        max_tokens: int = 4096,
    ) -> str:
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

        last_error = None
        for attempt in range(self._config.max_retries + 1):
            try:
                response = await self._client.post(
                    f"{self._config.base_url}/chat/completions",
                    headers=headers,
                    json=payload,
                )
                response.raise_for_status()
                data = response.json()

                if "choices" not in data or not data["choices"]:
                    raise LLMError("Invalid response: no choices returned")

                return data["choices"][0]["message"]["content"]

            except httpx.HTTPStatusError as e:
                last_error = e
                if e.response.status_code >= 500 and attempt < self._config.max_retries:
                    continue
                raise LLMError(f"LLM API HTTP error: {e.response.status_code}") from e
            except httpx.RequestError as e:
                last_error = e
                if attempt < self._config.max_retries:
                    continue
                raise LLMError(f"LLM API request failed: {e}") from e
            except (KeyError, json.JSONDecodeError) as e:
                raise LLMError(f"Invalid response format: {e}") from e

        raise LLMError(f"LLM API call failed after retries: {last_error}")

    async def complete_structured(
        self,
        prompt: str,
        response_format: dict[str, Any],
        system_prompt: str | None = None,
    ) -> dict[str, Any]:
        format_str = json.dumps(response_format, ensure_ascii=False)

        system = (system_prompt or "") + (
            "\n\nYou MUST respond with ONLY valid JSON. "
            f"The JSON must match this schema: {format_str}\n"
            "Do not include markdown code blocks, explanations, or any text outside the JSON object."
        )

        response_text = await self.complete(prompt, system_prompt=system)

        text = response_text.strip()
        if text.startswith("```"):
            lines = text.split("\n")
            text = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])

        try:
            return json.loads(text)
        except json.JSONDecodeError:
            import re
            match = re.search(r'\{.*\}', text, re.DOTALL)
            if match:
                try:
                    return json.loads(match.group())
                except json.JSONDecodeError:
                    pass
            raise LLMError(f"Failed to parse structured response as JSON. Raw: {text[:200]}")

    async def close(self) -> None:
        await self._client.aclose()
