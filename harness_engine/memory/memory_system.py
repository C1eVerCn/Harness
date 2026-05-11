"""Memory System - Main entry point for memory operations."""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .session_memory import SessionMemoryStore, SessionMemory
    from .entity_resolver import EntityResolver
    from .pattern_learner import PatternLearner


class MemorySystem:
    """
    Main interface to the memory system.

    Provides unified access to:
    - Session Memory (in-memory, short-lived)
    - User Memory (vector DB, long-lived)
    - Domain Memory (vector DB, domain-isolated)
    - Pattern DB (learned patterns)
    """

    def __init__(
        self,
        session_store: "SessionMemoryStore",
        entity_resolver: "EntityResolver | None" = None,
        pattern_learner: "PatternLearner | None" = None,
    ):
        self._session_store = session_store
        self._entity_resolver = entity_resolver
        self._pattern_learner = pattern_learner

    @property
    def session_store(self) -> SessionMemoryStore:
        """Get session memory store."""
        return self._session_store

    def create_session(self, user_id: str, domain: str) -> "SessionMemory":
        """
        Create a new session.

        Args:
            user_id: User identifier
            domain: Domain identifier

        Returns:
            New session memory
        """
        return self._session_store.create_session(user_id, domain)

    def get_session(self, session_id: str) -> "SessionMemory | None":
        """
        Get a session by ID.

        Args:
            session_id: Session identifier

        Returns:
            Session if found
        """
        return self._session_store.get_session(session_id)

    async def resolve_entities(self, text: str, session_id: str) -> list["ExtractedEntity"]:
        """
        Resolve entities in text using memory context.

        Args:
            text: Text containing entity mentions
            session_id: Session for context

        Returns:
            List of resolved entities
        """
        if not self._entity_resolver:
            return []

        session = self.get_session(session_id)
        if not session:
            return []

        return await self._entity_resolver.resolve(text, session)

    async def learn_from_execution(
        self,
        plan_id: str,
        operation_type: str,
        success: bool,
        step_outputs: list[dict],
    ) -> None:
        """
        Learn from execution result.

        Args:
            plan_id: Execution plan ID
            operation_type: Type of operation executed
            success: Whether execution succeeded
            step_outputs: Outputs from each step
        """
        if not self._pattern_learner:
            return

        await self._pattern_learner.learn(
            plan_id=plan_id,
            operation_type=operation_type,
            success=success,
            step_outputs=step_outputs,
        )

    def shutdown(self) -> None:
        """Clean shutdown of memory system."""
        # Clean up expired sessions
        self._session_store.cleanup_expired()
