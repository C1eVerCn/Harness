"""Pattern Learning - Learns from execution history."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass
class LearnedPattern:
    """A pattern learned from execution history."""

    pattern_id: str
    pattern_type: str                           # 'sequence' | 'frequency' | 'error'
    trigger: str                               # What triggers this pattern
    pattern: str                               # The pattern itself
    confidence: float
    sample_count: int = 0
    created_at: datetime = field(default_factory=datetime.now)
    last_used_at: datetime | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ErrorPattern(LearnedPattern):
    """A pattern related to errors."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.pattern_type = "error"


@dataclass
class SequencePattern(LearnedPattern):
    """A pattern related to execution sequences."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.pattern_type = "sequence"


class PatternLearner:
    """
    Learns patterns from execution history.

    Extracts:
    - Execution sequences (e.g., "approval通常需要先查订单")
    - Error patterns (e.g., "金额>10万时容易失败")
    - Frequency patterns (e.g., "下午3点请求量大")
    """

    def __init__(self):
        self._patterns: dict[str, LearnedPattern] = {}

    async def learn(
        self,
        plan_id: str,
        operation_type: str,
        success: bool,
        step_outputs: list[dict[str, Any]],
    ) -> list[LearnedPattern]:
        """
        Learn from an execution result.

        Args:
            plan_id: Execution plan ID
            operation_type: Type of operation
            success: Whether execution succeeded
            step_outputs: Outputs from each step

        Returns:
            List of new patterns learned
        """
        new_patterns = []

        # Learn from successful execution
        if success:
            pattern = await self._learn_sequence(plan_id, operation_type, step_outputs)
            if pattern:
                new_patterns.append(pattern)

        # Learn from failed execution
        else:
            pattern = await self._learn_error(plan_id, operation_type, step_outputs)
            if pattern:
                new_patterns.append(pattern)

        # Store patterns
        for p in new_patterns:
            self._patterns[p.pattern_id] = p

        return new_patterns

    async def _learn_sequence(
        self,
        plan_id: str,
        operation_type: str,
        step_outputs: list[dict[str, Any]],
    ) -> LearnedPattern | None:
        """
        Learn an execution sequence pattern.

        Args:
            plan_id: Execution plan ID
            operation_type: Type of operation
            step_outputs: Step outputs

        Returns:
            Learned pattern if significant
        """
        if len(step_outputs) < 2:
            return None

        # Build sequence description
        steps = [f"step{i}:{out.get('capability_id', 'unknown')}" for i, out in enumerate(step_outputs)]
        sequence = " → ".join(steps)

        # Check if this is a common sequence
        sequence_pattern_id = f"{operation_type}:{sequence}"

        # Simple frequency counting
        existing = self._patterns.get(sequence_pattern_id)
        if existing:
            existing.sample_count += 1
            existing.last_used_at = datetime.now()
            # Increase confidence with more samples
            existing.confidence = min(0.95, existing.confidence + 0.05)
            return None

        # New pattern
        return SequencePattern(
            pattern_id=sequence_pattern_id,
            pattern_type="sequence",
            trigger=operation_type,
            pattern=sequence,
            confidence=0.5,  # Start with low confidence
            sample_count=1,
        )

    async def _learn_error(
        self,
        plan_id: str,
        operation_type: str,
        step_outputs: list[dict[str, Any]],
    ) -> LearnedPattern | None:
        """
        Learn an error pattern.

        Args:
            plan_id: Execution plan ID
            operation_type: Type of operation
            step_outputs: Step outputs

        Returns:
            Learned pattern if significant
        """
        # Find the failed step
        failed_step = None
        error_msg = ""
        for out in step_outputs:
            if not out.get("success", True):
                failed_step = out
                error_msg = out.get("error", "")
                break

        if not failed_step:
            return None

        # Extract error characteristics
        error_pattern_id = f"{operation_type}:error:{failed_step.get('capability_id', 'unknown')}"

        existing = self._patterns.get(error_pattern_id)
        if existing:
            existing.sample_count += 1
            existing.last_used_at = datetime.now()
            return None

        return ErrorPattern(
            pattern_id=error_pattern_id,
            pattern_type="error",
            trigger=operation_type,
            pattern=error_msg,
            confidence=0.6,
            sample_count=1,
            metadata={
                "failed_capability": failed_step.get("capability_id"),
                "error_message": error_msg,
            },
        )

    def match(self, operation_type: str) -> list[LearnedPattern]:
        """
        Find patterns relevant to an operation type.

        Args:
            operation_type: Type of operation

        Returns:
            Relevant patterns sorted by confidence
        """
        relevant = [
            p for p in self._patterns.values()
            if p.trigger == operation_type
        ]
        return sorted(relevant, key=lambda p: p.confidence, reverse=True)

    def get_all_patterns(self) -> list[LearnedPattern]:
        """Get all learned patterns."""
        return list(self._patterns.values())
