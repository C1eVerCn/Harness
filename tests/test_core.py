"""Tests for core interfaces."""

import pytest
from datetime import datetime

from harness_engine.core.interfaces import (
    ExecutionStatus,
    StructuredInput,
    ExecutionPlan,
    ExecutionResult,
    ExtractedEntity,
    Checkpoint,
    Capability,
    CapabilityInvocation,
    SafeOutput,
)
from harness_engine.core.state_machine import ExecutionStateMachine


class TestExecutionStatus:
    """Tests for ExecutionStatus enum."""

    def test_status_values(self):
        """Test all status values exist."""
        assert ExecutionStatus.PENDING
        assert ExecutionStatus.RUNNING
        assert ExecutionStatus.CHECKPOINT
        assert ExecutionStatus.COMPLETED
        assert ExecutionStatus.FAILED
        assert ExecutionStatus.ROLLED_BACK


class TestStructuredInput:
    """Tests for StructuredInput."""

    def test_create_structured_input(self):
        """Test creating structured input."""
        input_data = StructuredInput(
            raw_text="帮我查工单WO-2025-0001",
            normalized_text="帮我查工单WO-2025-0001",
            operation_type="work_order.query",
            confidence=0.95,
        )

        assert input_data.raw_text == "帮我查工单WO-2025-0001"
        assert input_data.operation_type == "work_order.query"
        assert input_data.confidence == 0.95


class TestExtractedEntity:
    """Tests for ExtractedEntity."""

    def test_create_entity(self):
        """Test creating an extracted entity."""
        entity = ExtractedEntity(
            entity_type="order_id",
            raw_value="WO-2025-0001",
            resolved_value={"type": "work_order", "value": "WO-2025-0001"},
            confidence=0.9,
        )

        assert entity.entity_type == "order_id"
        assert entity.raw_value == "WO-2025-0001"
        assert entity.confidence == 0.9


class TestCheckpoint:
    """Tests for Checkpoint."""

    def test_create_checkpoint(self):
        """Test creating a checkpoint."""
        checkpoint = Checkpoint(
            checkpoint_id="cp-001",
            plan_id="plan-001",
            step_index=2,
            status=ExecutionStatus.RUNNING,
            state={"step": 2, "data": "test"},
        )

        assert checkpoint.checkpoint_id == "cp-001"
        assert checkpoint.plan_id == "plan-001"
        assert checkpoint.step_index == 2


class TestStateMachine:
    """Tests for ExecutionStateMachine."""

    def test_valid_transition(self):
        """Test valid state transition."""
        sm = ExecutionStateMachine()

        assert sm.can_transition(ExecutionStatus.PENDING, ExecutionStatus.RUNNING)
        assert sm.can_transition(ExecutionStatus.RUNNING, ExecutionStatus.CHECKPOINT)
        assert sm.can_transition(ExecutionStatus.RUNNING, ExecutionStatus.COMPLETED)

    def test_invalid_transition(self):
        """Test invalid state transition."""
        sm = ExecutionStateMachine()

        assert not sm.can_transition(ExecutionStatus.COMPLETED, ExecutionStatus.RUNNING)
        assert not sm.can_transition(ExecutionStatus.ROLLED_BACK, ExecutionStatus.RUNNING)

    def test_terminal_states(self):
        """Test terminal state detection."""
        sm = ExecutionStateMachine()

        assert sm.is_terminal(ExecutionStatus.COMPLETED)
        assert sm.is_terminal(ExecutionStatus.ROLLED_BACK)
        assert not sm.is_terminal(ExecutionStatus.RUNNING)

    def test_get_allowed_transitions(self):
        """Test getting allowed transitions."""
        sm = ExecutionStateMachine()

        allowed = sm.get_allowed_transitions(ExecutionStatus.RUNNING)
        assert ExecutionStatus.COMPLETED in allowed
        assert ExecutionStatus.FAILED in allowed
        assert ExecutionStatus.CHECKPOINT in allowed
