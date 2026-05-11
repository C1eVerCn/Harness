"""Embedding model interface."""

from abc import ABC, abstractmethod
from typing import Protocol


class EmbeddingModel(Protocol):
    """Protocol for embedding models."""

    async def embed(self, text: str) -> list[float]:
        """Generate embedding for a single text."""
        ...

    async def embed_batch(self, texts: list[str]) -> list[list[float]]:
        """Generate embeddings for multiple texts."""
        ...


class DefaultEmbedding:
    """
    Default embedding using Minimax API.

    Note: Requires MINIMAX_API_KEY environment variable or config.
    """

    def __init__(self, api_key: str = "", model: str = "embarize"):
        self._api_key = api_key
        self._model = model
        self._dimension = 1024  # Default dimension for minimax embeddings

    async def embed(self, text: str) -> list[float]:
        """Generate embedding using Minimax embedding API."""
        import httpx

        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

        payload = {
            "model": self._model,
            "texts": [text],
        }

        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                "https://api.minimax.chat/v1/embeddings",
                headers=headers,
                json=payload,
            )
            response.raise_for_status()
            data = response.json()

            if "data" not in data or not data["data"]:
                raise ValueError("No embedding returned")

            return data["data"][0]["embedding"]

    async def embed_batch(self, texts: list[str]) -> list[list[float]]:
        """Generate embeddings for multiple texts."""
        import httpx

        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

        payload = {
            "model": self._model,
            "texts": texts,
        }

        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                "https://api.minimax.chat/v1/embeddings",
                headers=headers,
                json=payload,
            )
            response.raise_for_status()
            data = response.json()

            embeddings = []
            for item in data.get("data", []):
                embeddings.append(item["embedding"])

            return embeddings

    @property
    def dimension(self) -> int:
        """Return embedding dimension."""
        return self._dimension
