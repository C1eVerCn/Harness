"""Planner - Converts StructuredInput to ExecutionPlan."""

from __future__ import annotations

from typing import Any, TYPE_CHECKING
from uuid import uuid4

from .interfaces import (
    StructuredInput,
    ExecutionPlan,
    CapabilityInvocation,
    ExecutionBarrier,
    CheckpointDefinition,
)
from .exceptions import HarnessError
from ..memory.pattern_learner import PatternLearner, LearnedPattern

if TYPE_CHECKING:
    from ..llm import LLMGateway


class PlannerConfig:
    """Configuration for Planner."""

    enable_llm_planning: bool = True
    enable_pattern_learning: bool = True
    max_capabilities_per_plan: int = 10
    require_barrier_for_write: bool = True


class Planner:
    """
    Converts StructuredInput into ExecutionPlan.

    Uses:
    - LLM for intent classification and capability mapping
    - PatternLearner for historical success patterns
    - Session context for entity resolution
    """

    def __init__(
        self,
        llm_gateway: LLMGateway | None = None,
        pattern_learner: PatternLearner | None = None,
        config: PlannerConfig | None = None,
    ):
        self._llm = llm_gateway
        self._patterns = pattern_learner or PatternLearner()
        self._config = config or PlannerConfig()

    async def create_plan(
        self,
        structured: StructuredInput,
        session_context: dict[str, Any] | None = None,
    ) -> ExecutionPlan:
        """
        Create an execution plan from structured input.

        Args:
            structured: Processed input from InputHarness
            session_context: Optional session context

        Returns:
            ExecutionPlan ready for ExecutionHarness

        Raises:
            HarnessError: If planning fails
        """
        plan = ExecutionPlan(
            plan_id=str(uuid4()),
            operation_type=structured.operation_type,
        )

        # Step 1: Try pattern-based planning
        if self._config.enable_pattern_learning:
            patterns = self._patterns.match(structured.operation_type)
            if patterns:
                return self._build_plan_from_patterns(patterns, structured)

        # Step 2: Use LLM for planning
        if self._config.enable_llm_planning and self._llm:
            try:
                return await self._create_llm_plan(structured)
            except Exception:
                pass  # Fall back to simple planning

        # Step 3: Simple single-capability plan
        return self._create_simple_plan(structured)

    async def _create_llm_plan(self, structured: StructuredInput) -> ExecutionPlan:
        """Create plan using LLM."""
        prompt = f"""Based on the user input, create an execution plan.

Operation: {structured.operation_type}
Entities: {[e.raw_value for e in structured.detected_entities]}
Parameters: {structured.parameters}

Available capabilities (format: domain.capability_name):
- work_order.query: Query work order by ID
- work_order.create: Create new work order
- work_order.approve: Approve pending work order
- work_order.reject: Reject pending work order

Respond with a JSON plan:
{{
  "capabilities": [
    {{"capability_id": "domain.capability", "parameters": {{}}}}
  ],
  "barriers": [],
  "checkpoints": []
}}

If approval is needed for write operations, add a barrier.
"""

        response = await self._llm.generate_response(prompt)

        import json
        try:
            plan_data = json.loads(response.content)
        except json.JSONDecodeError:
            raise HarnessError("Failed to parse LLM plan response")

        plan = ExecutionPlan(
            plan_id=str(uuid4()),
            operation_type=structured.operation_type,
        )

        for cap_data in plan_data.get("capabilities", []):
            plan.capabilities.append(CapabilityInvocation(
                capability_id=cap_data["capability_id"],
                parameters=cap_data.get("parameters", {}),
            ))

        for barrier_data in plan_data.get("barriers", []):
            plan.barriers.append(ExecutionBarrier(
                barrier_id=str(uuid4()),
                type=barrier_data.get("type", "human_approval"),
                blocking=barrier_data.get("blocking", True),
            ))

        return plan

    def _build_plan_from_patterns(
        self,
        patterns: list[LearnedPattern],
        structured: StructuredInput,
    ) -> ExecutionPlan:
        """Build plan from matched patterns."""
        best_pattern = patterns[0]

        plan = ExecutionPlan(
            plan_id=str(uuid4()),
            operation_type=structured.operation_type,
        )

        # Parse pattern string to extract capabilities
        # Format: "capability1 → capability2 → capability3"
        steps = best_pattern.pattern.split(" → ")

        for step in steps[:self._config.max_capabilities_per_plan]:
            step = step.strip()
            if step:
                # Extract capability name and parameters
                capability_id = f"{structured.operation_type.split('.')[0]}.{step}"
                plan.capabilities.append(CapabilityInvocation(
                    capability_id=capability_id,
                    parameters=structured.parameters,
                ))

        return plan

    def _create_simple_plan(self, structured: StructuredInput) -> ExecutionPlan:
        """Create a simple single-capability plan."""
        domain = structured.operation_type.split(".")[0] if "." in structured.operation_type else "work_order"
        action = structured.operation_type.split(".")[-1] if "." in structured.operation_type else "query"

        plan = ExecutionPlan(
            plan_id=str(uuid4()),
            operation_type=structured.operation_type,
        )

        invocation = CapabilityInvocation(
            capability_id=f"{domain}.{action}",
            parameters=structured.parameters,
        )

        # Add barrier for write operations
        if self._config.require_barrier_for_write and action in ("create", "approve", "reject"):
            plan.barriers.append(ExecutionBarrier(
                barrier_id=str(uuid4()),
                type="human_approval",
                blocking=True,
                approvers=["manager", "admin"],
            ))

        plan.capabilities.append(invocation)

        return plan

    async def learn_from_execution(
        self,
        plan: ExecutionPlan,
        success: bool,
    ) -> None:
        """
        Learn from plan execution for future planning.

        Args:
            plan: Executed plan
            success: Whether execution succeeded
        """
        if not self._config.enable_pattern_learning:
            return

        # Learn successful patterns
        if success and len(plan.capabilities) > 1:
            pattern_str = " → ".join(
                c.capability_id.split(".")[-1] for c in plan.capabilities
            )
            await self._patterns.learn(
                plan_id=plan.plan_id,
                operation_type=plan.operation_type,
                success=True,
                step_outputs=[{"capability_id": c.capability_id, "success": True} for c in plan.capabilities],
            )
