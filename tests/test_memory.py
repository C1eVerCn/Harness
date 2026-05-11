"""Tests for Memory System."""

import pytest
from datetime import datetime

from harness_engine.memory import SessionMemory, SessionMemoryStore, PatternLearner, LearnedPattern
from harness_engine.core.interfaces import ExecutionStatus


class TestSessionMemory:
    """Tests for SessionMemory."""

    def test_create_session(self):
        """Test creating a session."""
        session = SessionMemory.create(
            user_id="user-001",
            domain="auto",
            ttl_minutes=30,
        )

        assert session.user_id == "user-001"
        assert session.domain == "auto"
        assert session.session_id
        assert session.expires_at is not None

    def test_cache_entity(self):
        """Test entity caching."""
        session = SessionMemory.create(user_id="user-001", domain="auto")

        session.cache_entity("张三", {"id": "EMP-001", "name": "张三"})
        resolved = session.get_cached_entity("张三")

        assert resolved == {"id": "EMP-001", "name": "张三"}

    def test_get_cached_entity_not_found(self):
        """Test getting non-existent entity."""
        session = SessionMemory.create(user_id="user-001", domain="auto")

        resolved = session.get_cached_entity("不存在的")
        assert resolved is None

    def test_session_expiry(self):
        """Test session expiry check."""
        session = SessionMemory.create(user_id="user-001", domain="auto", ttl_minutes=0)

        # TTL of 0 means immediate expiry
        assert session.is_expired() == True


class TestSessionMemoryStore:
    """Tests for SessionMemoryStore."""

    def test_create_session(self):
        """Test creating a session via store."""
        store = SessionMemoryStore(default_ttl_minutes=30)

        session = store.create_session(user_id="user-001", domain="auto")

        assert session.user_id == "user-001"
        assert session.domain == "auto"

    def test_get_session(self):
        """Test getting a session."""
        store = SessionMemoryStore()

        created = store.create_session(user_id="user-001", domain="auto")
        retrieved = store.get_session(created.session_id)

        assert retrieved is not None
        assert retrieved.session_id == created.session_id

    def test_delete_session(self):
        """Test deleting a session."""
        store = SessionMemoryStore()

        session = store.create_session(user_id="user-001", domain="auto")
        deleted = store.delete_session(session.session_id)

        assert deleted
        assert store.get_session(session.session_id) is None

    def test_list_sessions(self):
        """Test listing sessions."""
        store = SessionMemoryStore()

        store.create_session(user_id="user-001", domain="auto")
        store.create_session(user_id="user-002", domain="auto")

        sessions = store.list_sessions()
        assert len(sessions) == 2

        sessions = store.list_sessions(user_id="user-001")
        assert len(sessions) == 1


class TestPatternLearner:
    """Tests for PatternLearner."""

    @pytest.mark.asyncio
    async def test_learn_from_success(self):
        """Test learning from successful execution."""
        learner = PatternLearner()

        step_outputs = [
            {"capability_id": "check_order", "success": True},
            {"capability_id": "send_notification", "success": True},
        ]

        patterns = await learner.learn(
            plan_id="plan-001",
            operation_type="approval.process",
            success=True,
            step_outputs=step_outputs,
        )

        assert len(patterns) > 0

    @pytest.mark.asyncio
    async def test_learn_from_failure(self):
        """Test learning from failed execution."""
        learner = PatternLearner()

        step_outputs = [
            {"capability_id": "check_order", "success": True},
            {"capability_id": "approve", "success": False, "error": "金额超限"},
        ]

        patterns = await learner.learn(
            plan_id="plan-002",
            operation_type="approval.process",
            success=False,
            step_outputs=step_outputs,
        )

        # Should learn error pattern
        assert any(p.pattern_type == "error" for p in patterns)

    def test_match_patterns(self):
        """Test matching patterns."""
        learner = PatternLearner()

        # Manually add a pattern
        from harness_engine.memory.pattern_learner import SequencePattern
        learner._patterns["test:pattern"] = SequencePattern(
            pattern_id="test:pattern",
            pattern_type="sequence",
            trigger="test.op",
            pattern="step1 → step2",
            confidence=0.9,
        )

        patterns = learner.match("test.op")
        assert len(patterns) == 1
        assert patterns[0].confidence == 0.9
