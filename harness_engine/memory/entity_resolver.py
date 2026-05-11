"""Entity Resolver - Resolves ambiguous entity references."""

from typing import Any, TYPE_CHECKING

from ..core.interfaces import ExtractedEntity
from ..core.exceptions import EntityResolutionError

if TYPE_CHECKING:
    from .session_memory import SessionMemory


class EntityResolver:
    """
    Resolves ambiguous entity references.

    Strategy:
    1. Exact match (ID, code pattern)
    2. Session context (recent mentions)
    3. User history (past mentions)
    4. Small model disambiguation (cloud API fallback)
    5. Request clarification (last resort)
    """

    def __init__(
        self,
        llm_disambiguator: Any = None,  # Optional LLM for disambiguation
        cache_results: bool = True,
    ):
        self._llm = llm_disambiguator
        self._cache_results = cache_results

    async def resolve(
        self,
        text: str,
        session: "SessionMemory",
    ) -> list[ExtractedEntity]:
        """
        Resolve entities in text using session context.

        Args:
            text: Text containing entity mentions
            session: Current session context

        Returns:
            List of resolved entities

        Raises:
            EntityResolutionError: If resolution fails
        """
        resolved = []

        for entity in session.detected_entities or []:
            # Try each resolution strategy in order
            result = await self._resolve_single(entity, session)
            if result:
                resolved.append(result)

        return resolved

    async def _resolve_single(
        self,
        entity: ExtractedEntity,
        session: "SessionMemory",
    ) -> ExtractedEntity | None:
        """
        Resolve a single entity using multiple strategies.

        Args:
            entity: Entity to resolve
            session: Session context

        Returns:
            Resolved entity, or None if cannot resolve
        """
        raw = entity.raw_value

        # Strategy 1: Check session cache
        cached = session.get_cached_entity(raw)
        if cached:
            entity.resolved_value = cached
            entity.confidence = 0.95
            return entity

        # Strategy 2: Try to match pattern (exact ID, code, etc.)
        resolved = await self._match_pattern(raw, session)
        if resolved:
            entity.resolved_value = resolved
            entity.confidence = 0.9
            if self._cache_results:
                session.cache_entity(raw, resolved)
            return entity

        # Strategy 3: LLM disambiguation (if available)
        if self._llm:
            try:
                resolved = await self._llm_disambiguate(raw, session)
                if resolved:
                    entity.resolved_value = resolved
                    entity.confidence = 0.8
                    if self._cache_results:
                        session.cache_entity(raw, resolved)
                    return entity
            except Exception:
                pass  # Fall through to next strategy

        # Strategy 4: Cannot resolve - needs clarification
        entity.confidence = 0.0
        return entity

    async def _match_pattern(self, raw: str, session: "SessionMemory") -> Any | None:
        """
        Try to match entity against known patterns.

        Args:
            raw: Raw entity text
            session: Session context

        Returns:
            Resolved value if pattern matches
        """
        import re

        patterns = {
            # Order ID: WO-2025-XXXX
            r"^WO-\d{4}-\d{4}$": ("work_order", "order_id"),
            # Employee ID: EMP-XXXX
            r"^EMP-\d{4}$": ("employee", "emp_id"),
            # Generic number: ID-XXXX
            r"^ID-\d+$": ("generic_id", "id"),
        }

        for pattern, (entity_type, field_name) in patterns.items():
            if re.match(pattern, raw):
                return {
                    "type": entity_type,
                    "value": raw,
                    "field": field_name,
                }

        return None

    async def _llm_disambiguate(
        self,
        raw: str,
        session: "SessionMemory",
    ) -> Any | None:
        """
        Use LLM to disambiguate entity.

        Args:
            raw: Raw entity text
            session: Session context

        Returns:
            Resolved value if LLM succeeds

        Raises:
            Exception: If LLM call fails
        """
        if not self._llm:
            return None

        # Build context for LLM
        context = {
            "recent_entities": list(session.entity_cache.keys())[-5:],
            "operation_type": session.context.operation_type,
            "user_id": session.user_id,
        }

        return await self._llm.disambiguate(raw, context)


class DisambiguationResult:
    """Result of entity disambiguation."""

    def __init__(
        self,
        resolved_value: Any,
        confidence: float,
        method: str,  # 'exact', 'pattern', 'llm', 'context', 'failed'
        needs_clarification: bool = False,
    ):
        self.resolved_value = resolved_value
        self.confidence = confidence
        self.method = method
        self.needs_clarification = needs_clarification
