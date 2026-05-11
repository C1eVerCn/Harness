"""Core interfaces and data structures for Harness Engineering Framework."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any
from uuid import uuid4


class ExecutionStatus(Enum):
    """Execution lifecycle status."""

    PENDING = "pending"
    RUNNING = "running"
    CHECKPOINT = "checkpoint"
    WAITING_BARRIER = "waiting_barrier"
    COMPLETED = "completed"
    FAILED = "failed"
    RETRY_EXHAUSTED = "retry_exhausted"
    ROLLED_BACK = "rolled_back"
    NEEDS_INTERVENTION = "needs_intervention"


@dataclass
class ExtractedEntity:
    """An entity extracted from user input."""

    entity_type: str                    # e.g., "person", "order", "amount"
    raw_value: str                     # Original text
    resolved_value: Any = None          # Resolved/coerced value
    confidence: float = 1.0
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class StructuredInput:
    """
    Processed input ready for execution planning.

    Produced by Input Harness.
    """

    raw_text: str
    normalized_text: str
    detected_entities: list[ExtractedEntity] = field(default_factory=list)
    operation_type: str = ""            # e.g., "approval.process"
    parameters: dict[str, Any] = field(default_factory=dict)
    confidence: float = 1.0
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class Capability:
    """
    Generic capability definition.

    Capabilities are domain-agnostic operations that can be performed.
    """

    id: str                             # e.g., "entity.read"
    category: str                        # read/write/delete/execute
    name: str = ""
    description: str = ""
    pre_conditions: list["Condition"] = field(default_factory=list)
    post_conditions: list["Condition"] = field(default_factory=list)
    reversible: bool = False
    compensation_capability_id: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class Condition:
    """A condition that must be satisfied."""

    type: str                           # e.g., "has_permission", "field_exists"
    field: str = ""
    operator: str = ""                  # e.g., "==", ">", "in"
    value: Any = None


@dataclass
class CapabilityInvocation:
    """A single capability invocation in an execution plan."""

    capability_id: str
    parameters: dict[str, Any] = field(default_factory=dict)
    pre_conditions: list[Condition] = field(default_factory=list)
    post_conditions: list[Condition] = field(default_factory=list)
    retry_policy: "RetryPolicy | None" = None
    compensation_capability_id: str | None = None


@dataclass
class CheckpointDefinition:
    """Definition of a checkpoint in an execution plan."""

    checkpoint_id: str
    step_index: int
    description: str = ""
    state_to_save: list[str] = field(default_factory=list)  # Which state fields to persist


@dataclass
class ExecutionBarrier:
    """
    A barrier that blocks execution until some condition is met.

    Used for irreversible operations requiring human approval or multi-party signoff.
    """

    barrier_id: str
    type: str                           # 'human_approval' | 'multi_party_signoff' | 'external_verification'
    blocking: bool = True
    timeout_seconds: int = 3600
    fallback: str = "abort"           # 'skip' | 'abort' | 'compensate'
    approvers: list[str] = field(default_factory=list)  # User IDs or roles
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class CompensatingAction:
    """An action to compensate for a failed operation."""

    capability_id: str
    parameters: dict[str, Any] = field(default_factory=dict)
    order: int = 0                     # Execution order (for rollback sequence)


@dataclass
class ExecutionPlan:
    """
    A complete execution plan ready for the Execution Harness.

    Produced by Domain Bridge.
    """

    plan_id: str = field(default_factory=lambda: str(uuid4()))
    operation_type: str = ""
    capabilities: list[CapabilityInvocation] = field(default_factory=list)
    checkpoints: list[CheckpointDefinition] = field(default_factory=list)
    barriers: list[ExecutionBarrier] = field(default_factory=list)
    compensating_actions: list[CompensatingAction] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class Checkpoint:
    """
    A persisted checkpoint of execution state.

    Used for recovery after failure.
    """

    checkpoint_id: str
    plan_id: str
    step_index: int
    status: ExecutionStatus
    state: dict[str, Any] = field(default_factory=dict)
    step_outputs: list[dict[str, Any]] = field(default_factory=list)
    created_at: datetime = field(default_factory=datetime.now)
    expires_at: datetime | None = None


@dataclass
class StepOutput:
    """Output from a single step execution."""

    step_index: int
    capability_id: str
    success: bool
    output: Any = None
    error: str | None = None
    duration_ms: float = 0.0


@dataclass
class ExecutionResult:
    """
    Result of executing an ExecutionPlan.

    Produced by Execution Harness.
    """

    plan_id: str
    status: ExecutionStatus
    step_outputs: list[StepOutput] = field(default_factory=list)
    checkpoints_reached: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    audit_id: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class SafeOutput:
    """
    Sanitized output ready to be sent to user.

    Produced by Output Harness.
    """

    content: str
    format: str = "text"               # markdown/json/text
    source: str = ""                   # e.g., "system_api", "llm"
    audit_id: str = ""
    pii_detected: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class UserPreferences:
    """User preferences for interaction."""

    user_id: str
    preferred_format: str = "text"    # markdown/json/text
    notification_channel: str = "feishu"
    language: str = "zh-CN"
    timezone: str = "Asia/Shanghai"


class ExecutionController(ABC):
    """
    Main execution controller interface.

    Orchestrates the full execution lifecycle:
    Input Harness → Memory System → Domain Bridge → Execution Harness → Output Harness
    """

    @abstractmethod
    async def execute(self, raw_input: str, user_id: str, domain: str) -> SafeOutput:
        """Execute a user command end-to-end."""
        ...

    @abstractmethod
    async def resume(self, plan_id: str) -> SafeOutput:
        """Resume an interrupted execution from checkpoint."""
        ...

    @abstractmethod
    async def get_status(self, plan_id: str) -> ExecutionResult:
        """Get the status of an execution."""
        ...
