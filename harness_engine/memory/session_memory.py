"""Session Memory - In-memory storage for current session context."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any
from uuid import uuid4

from ..core.interfaces import ExtractedEntity, StepOutput


@dataclass
class SessionContext:
    """Current execution context within a session."""

    plan_id: str = ""
    current_step: int = 0
    operation_type: str = ""
    parameters: dict[str, Any] = field(default_factory=dict)
    step_outputs: list[StepOutput] = field(default_factory=list)
    checkpoint_id: str | None = None


@dataclass
class SessionMemory:
    """
    In-memory session storage.

    Stores:
    - Session ID
    - User context (who is using the system)
    - Entity cache (recently mentioned entities)
    - Execution context (current plan state)
    """

    session_id: str
    user_id: str
    domain: str
    created_at: datetime = field(default_factory=datetime.now)
    last_accessed_at: datetime = field(default_factory=datetime.now)
    expires_at: datetime | None = None

    # Entity cache: "张三" -> ResolvedEntity
    entity_cache: dict[str, Any] = field(default_factory=dict)

    # Execution context
    context: SessionContext = field(default_factory=SessionContext)

    # Recent conversation history
    history: list[dict[str, Any]] = field(default_factory=list)

    def is_expired(self) -> bool:
        """Check if session has expired."""
        if self.expires_at is None:
            return False
        return datetime.now() > self.expires_at

    def update_access_time(self) -> None:
        """Update last accessed timestamp."""
        self.last_accessed_at = datetime.now()

    def cache_entity(self, raw_mention: str, resolved: Any) -> None:
        """
        Cache a resolved entity.

        Args:
            raw_mention: Raw text mention (e.g., "张三")
            resolved: Resolved entity value
        """
        self.entity_cache[raw_mention] = {
            "resolved": resolved,
            "resolved_at": datetime.now(),
        }

    def get_cached_entity(self, raw_mention: str) -> Any | None:
        """
        Get a cached entity.

        Args:
            raw_mention: Raw text mention

        Returns:
            Resolved value if cached, None otherwise
        """
        cached = self.entity_cache.get(raw_mention)
        if cached:
            return cached["resolved"]
        return None

    def add_history(self, role: str, content: str, metadata: dict | None = None) -> None:
        """
        Add to conversation history.

        Args:
            role: 'user' or 'assistant'
            content: Message content
            metadata: Optional metadata
        """
        self.history.append({
            "role": role,
            "content": content,
            "timestamp": datetime.now().isoformat(),
            "metadata": metadata or {},
        })

    @classmethod
    def create(
        cls,
        user_id: str,
        domain: str,
        ttl_minutes: int = 30,
    ) -> "SessionMemory":
        """
        Create a new session.

        Args:
            user_id: User identifier
            domain: Domain identifier
            ttl_minutes: Session TTL in minutes

        Returns:
            New session memory
        """
        return cls(
            session_id=str(uuid4()),
            user_id=user_id,
            domain=domain,
            expires_at=datetime.now() + timedelta(minutes=ttl_minutes),
        )


class SessionMemoryStore:
    """
    In-memory store for session memories.

    Manages session lifecycle and provides access to sessions.
    """

    def __init__(self, default_ttl_minutes: int = 30):
        self._sessions: dict[str, SessionMemory] = {}
        self._default_ttl = default_ttl_minutes

    def create_session(
        self,
        user_id: str,
        domain: str,
        ttl_minutes: int | None = None,
    ) -> SessionMemory:
        """
        Create a new session.

        Args:
            user_id: User identifier
            domain: Domain identifier
            ttl_minutes: Optional TTL override

        Returns:
            New session memory
        """
        session = SessionMemory.create(
            user_id=user_id,
            domain=domain,
            ttl_minutes=ttl_minutes or self._default_ttl,
        )
        self._sessions[session.session_id] = session
        return session

    def get_session(self, session_id: str) -> SessionMemory | None:
        """
        Get a session by ID.

        Args:
            session_id: Session identifier

        Returns:
            Session if found and not expired, None otherwise
        """
        session = self._sessions.get(session_id)
        if session and not session.is_expired():
            session.update_access_time()
            return session
        elif session:
            # Clean up expired session
            del self._sessions[session_id]
        return None

    def delete_session(self, session_id: str) -> bool:
        """
        Delete a session.

        Args:
            session_id: Session identifier

        Returns:
            True if deleted, False if not found
        """
        if session_id in self._sessions:
            del self._sessions[session_id]
            return True
        return False

    def cleanup_expired(self) -> int:
        """
        Remove all expired sessions.

        Returns:
            Number of sessions cleaned up
        """
        expired = [
            sid for sid, session in self._sessions.items()
            if session.is_expired()
        ]
        for sid in expired:
            del self._sessions[sid]
        return len(expired)

    def list_sessions(self, user_id: str | None = None) -> list[SessionMemory]:
        """
        List all sessions.

        Args:
            user_id: Optional filter by user

        Returns:
            List of sessions
        """
        sessions = list(self._sessions.values())
        if user_id:
            sessions = [s for s in sessions if s.user_id == user_id]
        return sessions
