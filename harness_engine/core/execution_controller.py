"""Execution Controller - Main orchestrator for Harness Engine."""

from __future__ import annotations

from datetime import datetime
from typing import Any, TYPE_CHECKING
from uuid import uuid4

from .interfaces import (
    ExecutionController,
    ExecutionResult,
    ExecutionStatus,
    SafeOutput,
    StructuredInput,
    ExecutionPlan,
    CapabilityInvocation,
    Checkpoint,
    StepOutput,
)
from .exceptions import HarnessError, RecoveryError

if TYPE_CHECKING:
    from ..input import InputHarness
    from ..memory import SessionMemoryStore, EntityResolver, PatternLearner
    from ..memory.session_memory import SessionMemory
    from ..domain import DomainBridge
    from ..execution import CheckpointManager, BarrierController, RetryPolicy
    from ..output import OutputHarness, AuditLogger


class HarnessEngineConfig:
    """Configuration for Harness Engine."""

    enable_checkpoint: bool = True
    enable_barriers: bool = True
    enable_audit: bool = True
    default_domain: str = "work_order"
    session_ttl_minutes: int = 30


class HarnessEngine(ExecutionController):
    """
    Main execution controller for Harness Engine.

    Orchestrates the full pipeline:
    InputHarness → Memory → Planner → DomainBridge → ExecutionHarness → OutputHarness

    Provides:
    - End-to-end execution from raw input to safe output
    - Checkpoint-based recovery for interrupted executions
    - Session management and context preservation
    """

    def __init__(
        self,
        input_harness: InputHarness,
        domain_bridge: DomainBridge,
        output_harness: OutputHarness,
        session_store: SessionMemoryStore,
        entity_resolver: EntityResolver,
        pattern_learner: PatternLearner,
        checkpoint_manager: CheckpointManager | None = None,
        barrier_controller: BarrierController | None = None,
        config: HarnessEngineConfig | None = None,
    ):
        self._input = input_harness
        self._domain = domain_bridge
        self._output = output_harness
        self._sessions = session_store
        self._resolver = entity_resolver
        self._patterns = pattern_learner
        self._checkpoint = checkpoint_manager
        if barrier_controller is None:
            from ..execution import BarrierController as _BarrierController
            self._barriers = _BarrierController()
        else:
            self._barriers = barrier_controller
        self._config = config or HarnessEngineConfig()

        self._audit_logger: AuditLogger | None = None

    def set_audit_logger(self, logger: AuditLogger) -> None:
        """Set audit logger for execution tracking."""
        self._audit = logger
        self._output.set_audit_logger(logger)

    async def execute(
        self,
        raw_input: str,
        user_id: str,
        domain: str | None = None,
    ) -> SafeOutput:
        """
        Execute a user command end-to-end.

        Pipeline:
        1. Input Processing (normalize, extract entities)
        2. Session Context (load/create session)
        3. Planning (LLM intent → ExecutionPlan)
        4. Entity Resolution (resolve all entity references)
        5. Execution (DomainBridge → capability)
        6. Output Processing (validate, sanitize, audit)

        Args:
            raw_input: Raw user input text
            user_id: User identifier
            domain: Target domain (optional, uses default if not specified)

        Returns:
            SafeOutput ready to send to user

        Raises:
            HarnessError: If any step fails
        """
        target_domain = domain or self._config.default_domain
        plan_id = str(uuid4())

        # Step 1: Get or create session
        session = self._sessions.get_session(user_id)
        if not session:
            session = self._sessions.create_session(user_id, target_domain)

        # Step 2: Process input
        structured = await self._input.process(raw_input)
        structured.operation_type = structured.operation_type or target_domain

        # Step 3: Create execution plan
        plan = await self._create_plan(structured, session, target_domain)

        # Step 4: Resolve entities using memory context
        resolved_params = await self._resolve_parameters(
            plan, session, structured
        )

        # Step 5: Execute plan
        result = await self._execute_plan(
            plan_id=plan_id,
            plan=plan,
            parameters=resolved_params,
            user_id=user_id,
        )

        # Step 6: Learn from execution
        await self._patterns.learn(
            plan_id=plan_id,
            operation_type=plan.operation_type,
            success=result.status == ExecutionStatus.COMPLETED,
            step_outputs=[{"capability_id": s.capability_id, "success": s.success} for s in result.step_outputs],
        )

        # Step 7: Process output
        safe_output = await self._output.process(result, result.metadata.get("raw_output", ""))

        return safe_output

    async def resume(self, plan_id: str) -> SafeOutput:
        """
        Resume an interrupted execution from checkpoint.

        Args:
            plan_id: Execution plan ID to resume

        Returns:
            SafeOutput from resumed execution

        Raises:
            RecoveryError: If recovery fails
        """
        if not self._checkpoint:
            raise RecoveryError("Checkpoint manager not configured")

        checkpoint = await self._checkpoint.load(plan_id)
        if not checkpoint:
            raise RecoveryError(f"No checkpoint found for plan {plan_id}")

        # Reconstruct execution state
        session = self._sessions.get_session(checkpoint.metadata.get("user_id", ""))
        if not session:
            raise RecoveryError(f"Session not found for checkpoint {plan_id}")

        # Resume execution from checkpoint step
        remaining_plan = ExecutionPlan(
            plan_id=plan_id,
            operation_type=checkpoint.metadata.get("operation_type", ""),
            capabilities=checkpoint.metadata.get("remaining_capabilities", []),
        )

        result = await self._execute_plan(
            plan_id=plan_id,
            plan=remaining_plan,
            parameters=checkpoint.metadata.get("parameters", {}),
            user_id=checkpoint.metadata.get("user_id", ""),
            resume_from_step=checkpoint.step_index,
        )

        return await self._output.process(result, result.metadata.get("raw_output", ""))

    async def get_status(self, plan_id: str) -> ExecutionResult:
        """
        Get the status of an execution.

        Args:
            plan_id: Execution plan ID

        Returns:
            ExecutionResult with current status
        """
        if self._checkpoint:
            checkpoint = await self._checkpoint.load(plan_id)
            if checkpoint:
                return ExecutionResult(
                    plan_id=plan_id,
                    status=checkpoint.status,
                    step_outputs=[],
                    metadata={"checkpoint": True},
                )

        return ExecutionResult(
            plan_id=plan_id,
            status=ExecutionStatus.PENDING,
            metadata={"error": "Plan not found"},
        )

    async def _create_plan(
        self,
        structured: StructuredInput,
        session: SessionMemory,
        target_domain: str,
    ) -> ExecutionPlan:
        """Create execution plan from structured input."""
        # Check pattern learner for known patterns
        matched_patterns = self._patterns.match(structured.operation_type or target_domain)

        if matched_patterns:
            # Use best matching pattern to build plan
            best = matched_patterns[0]
            plan = ExecutionPlan(
                plan_id=str(uuid4()),
                operation_type=structured.operation_type or target_domain,
            )
            # Reconstruct plan from pattern
            # (simplified - real impl would parse pattern string)
            plan.capabilities.append(CapabilityInvocation(
                capability_id=f"{target_domain}.{structured.operation_type.split('.')[-1]}" if structured.operation_type else f"{target_domain}.query",
                parameters=structured.parameters,
            ))
            return plan

        # No pattern match - create simple single-capability plan
        capability_name = structured.operation_type.split(".")[-1] if structured.operation_type else "query"

        return ExecutionPlan(
            plan_id=str(uuid4()),
            operation_type=structured.operation_type or target_domain,
            capabilities=[
                CapabilityInvocation(
                    capability_id=f"{target_domain}.{capability_name}",
                    parameters=structured.parameters,
                )
            ],
        )

    async def _resolve_parameters(
        self,
        plan: ExecutionPlan,
        session: SessionMemory,
        structured: StructuredInput,
    ) -> dict[str, Any]:
        """Resolve entity references in plan parameters."""
        resolved = {}

        for key, value in structured.parameters.items():
            if isinstance(value, str) and value in session.entity_cache:
                # Resolve from session cache
                resolved[key] = session.entity_cache[value]["resolved"]
            else:
                resolved[key] = value

        return resolved

    async def _execute_plan(
        self,
        plan_id: str,
        plan: ExecutionPlan,
        parameters: dict[str, Any],
        user_id: str,
        resume_from_step: int = 0,
    ) -> ExecutionResult:
        """Execute an execution plan."""
        result = ExecutionResult(
            plan_id=plan_id,
            status=ExecutionStatus.RUNNING,
            metadata={
                "user_id": user_id,
                "operation_type": plan.operation_type,
                "raw_output": "",
            },
        )

        try:
            for i, invocation in enumerate(plan.capabilities):
                if i < resume_from_step:
                    continue

                # Check barriers before execution
                if self._config.enable_barriers:
                    barrier = self._barriers.should_wait(invocation.capability_id, user_id)
                    if barrier:
                        result.status = ExecutionStatus.WAITING_BARRIER
                        return result

                # Execute capability
                step_output = await self._execute_capability(invocation, user_id, parameters)
                result.step_outputs.append(step_output)

                if not step_output.success:
                    result.status = ExecutionStatus.FAILED
                    result.errors.append(step_output.error or "Unknown error")
                    break

                # Save checkpoint
                if self._config.enable_checkpoint and self._checkpoint and i < len(plan.capabilities) - 1:
                    checkpoint = Checkpoint(
                        checkpoint_id=str(uuid4()),
                        plan_id=plan_id,
                        step_index=i + 1,
                        status=ExecutionStatus.RUNNING,
                        state={"parameters": parameters},
                    )
                    await self._checkpoint.save(checkpoint)

            if result.status == ExecutionStatus.RUNNING:
                result.status = ExecutionStatus.COMPLETED

        except Exception as e:
            result.status = ExecutionStatus.FAILED
            result.errors.append(str(e))

        return result

    async def _execute_capability(
        self,
        invocation: CapabilityInvocation,
        user_id: str,
        parameters: dict[str, Any],
    ) -> StepOutput:
        """Execute a single capability."""
        import time
        start = time.time()

        try:
            # Merge invocation parameters with resolved parameters
            full_params = {**parameters, **invocation.parameters}

            # Route to domain
            result = await self._domain.route_capability(invocation, user_id)

            return StepOutput(
                step_index=0,
                capability_id=invocation.capability_id,
                success=True,
                output=result,
                duration_ms=(time.time() - start) * 1000,
            )

        except Exception as e:
            return StepOutput(
                step_index=0,
                capability_id=invocation.capability_id,
                success=False,
                error=str(e),
                duration_ms=(time.time() - start) * 1000,
            )
