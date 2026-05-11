"""Qdrant vector store adapter."""

from dataclasses import dataclass, field
from typing import Any

import httpx

from .embedding import EmbeddingModel, DefaultEmbedding


@dataclass
class QdrantConfig:
    """Qdrant configuration."""

    url: str = "http://localhost:6333"  # TODO: Set via config
    api_key: str = ""  # TODO: Set via config
    collection_name: str = "harness_patterns"
    dimension: int = 1024
    distance: str = "Cosine"  # Cosine, Euclid, Dot


@dataclass
class SearchResult:
    """Search result from vector store."""

    id: str
    score: float
    payload: dict[str, Any]


class QdrantStore:
    """
    Qdrant vector store adapter.

    Provides:
    - Semantic search for patterns
    - Similarity-based retrieval
    - CRUD operations for vectors
    """

    def __init__(
        self,
        config: QdrantConfig | None = None,
        embedding_model: EmbeddingModel | None = None,
    ):
        self._config = config or QdrantConfig()
        self._embedding = embedding_model or DefaultEmbedding(
            api_key=self._config.api_key
        )
        self._client = httpx.AsyncClient(timeout=30.0)
        self._collection_initialized = False

    async def initialize(self) -> None:
        """Initialize or recreate the collection."""
        headers = {"api-key": self._config.api_key} if self._config.api_key else {}

        # Check if collection exists
        response = await self._client.get(
            f"{self._config.url}/collections/{self._config.collection_name}",
            headers=headers,
        )

        if response.status_code == 200:
            self._collection_initialized = True
            return

        # Create collection
        payload = {
            "name": self._config.collection_name,
            "vectors": {
                "size": self._config.dimension,
                "distance": self._config.distance,
            },
        }

        response = await self._client.put(
            f"{self._config.url}/collections/{self._config.collection_name}",
            headers=headers,
            json=payload,
        )
        response.raise_for_status()
        self._collection_initialized = True

    async def upsert(
        self,
        id: str,
        text: str,
        payload: dict[str, Any] | None = None,
    ) -> None:
        """
        Insert or update a vector.

        Args:
            id: Unique document ID
            text: Text content to embed
            payload: Additional metadata
        """
        if not self._collection_initialized:
            await self.initialize()

        embedding = await self._embedding.embed(text)
        headers = {"api-key": self._config.api_key} if self._config.api_key else {}

        document = {
            "id": id,
            "vector": embedding,
            "payload": {
                "text": text,
                **(payload or {}),
            },
        }

        response = await self._client.put(
            f"{self._config.url}/collections/{self._config.collection_name}/points",
            headers=headers,
            json={"points": [document]},
        )
        response.raise_for_status()

    async def search(
        self,
        query: str,
        limit: int = 5,
        filter_conditions: dict[str, Any] | None = None,
    ) -> list[SearchResult]:
        """
        Semantic search for similar vectors.

        Args:
            query: Search query text
            limit: Maximum results
            filter_conditions: Optional Qdrant filter conditions

        Returns:
            List of search results sorted by score
        """
        if not self._collection_initialized:
            await self.initialize()

        embedding = await self._embedding.embed(query)
        headers = {"api-key": self._config.api_key} if self._config.api_key else {}

        search_payload = {
            "vector": embedding,
            "limit": limit,
            "with_payload": True,
        }

        if filter_conditions:
            search_payload["filter"] = filter_conditions

        response = await self._client.post(
            f"{self._config.url}/collections/{self._config.collection_name}/points/search",
            headers=headers,
            json=search_payload,
        )
        response.raise_for_status()
        data = response.json()

        results = []
        for item in data.get("result", []):
            results.append(SearchResult(
                id=item["id"],
                score=item["score"],
                payload=item.get("payload", {}),
            ))

        return results

    async def delete(self, id: str) -> None:
        """Delete a vector by ID."""
        if not self._collection_initialized:
            await self.initialize()

        headers = {"api-key": self._config.api_key} if self._config.api_key else {}

        response = await self._client.delete(
            f"{self._config.url}/collections/{self._config.collection_name}/points/{id}",
            headers=headers,
        )
        response.raise_for_status()

    async def get(self, id: str) -> SearchResult | None:
        """Get a vector by ID."""
        if not self._collection_initialized:
            await self.initialize()

        headers = {"api-key": self._config.api_key} if self._config.api_key else {}

        response = await self._client.get(
            f"{self._config.url}/collections/{self._config.collection_name}/points/{id}",
            headers=headers,
        )

        if response.status_code == 404:
            return None

        response.raise_for_status()
        data = response.json()

        if "result" not in data:
            return None

        item = data["result"]
        return SearchResult(
            id=item["id"],
            score=1.0,
            payload=item.get("payload", {}),
        )

    async def close(self) -> None:
        """Close the HTTP client."""
        await self._client.aclose()
