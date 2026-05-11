"""Barrier Controller - Manages barriers for irreversible operations."""

from datetime import datetime, timedelta

from ..core.interfaces import ExecutionBarrier, ExecutionStatus
from ..core.exceptions import BarrierBlockedError


class BarrierController:
    """
    Controls execution barriers for irreversible operations.

    Handles:
    - Human approval gates
    - Multi-party signoff requirements
    - External verification
    - Timeout and fallback handling
    """

    def __init__(
        self,
        notification_handler: callable | None = None,
        default_timeout_seconds: int = 3600,
    ):
        """
        Initialize barrier controller.

        Args:
            notification_handler: Callback for sending approval notifications
            default_timeout_seconds: Default timeout for barriers
        """
        self._notification_handler = notification_handler
        self._default_timeout = default_timeout_seconds
        self._pending_barriers: dict[str, ExecutionBarrier] = {}

    async def evaluate(
        self,
        barrier: ExecutionBarrier,
        context: dict,
    ) -> tuple[bool, str]:
        """
        Evaluate whether execution can proceed through a barrier.

        Args:
            barrier: Barrier to evaluate
            context: Execution context

        Returns:
            Tuple of (can_proceed, reason)
        """
        # Check if barrier is blocking
        if not barrier.blocking:
            return True, "barrier not blocking"

        # Check if barrier is already resolved
        if barrier.barrier_id in self._pending_barriers:
            stored = self._pending_barriers[barrier.barrier_id]
            if self._is_resolved(stored):
                return True, "barrier already resolved"

        # Handle different barrier types
        if barrier.type == "human_approval":
            return await self._handle_human_approval(barrier, context)
        elif barrier.type == "multi_party_signoff":
            return await self._handle_multi_party(barrier, context)
        elif barrier.type == "external_verification":
            return await self._handle_external(barrier, context)

        return False, f"unknown barrier type: {barrier.type}"

    async def _handle_human_approval(
        self,
        barrier: ExecutionBarrier,
        context: dict,
    ) -> tuple[bool, str]:
        """Handle human approval barrier."""
        # Send notification to approvers
        if self._notification_handler and barrier.approvers:
            await self._notification_handler(
                type="approval_request",
                approvers=barrier.approvers,
                context=context,
            )

        # Mark as pending
        self._pending_barriers[barrier.barrier_id] = barrier

        return False, f"waiting for human approval from {barrier.approvers}"

    async def _handle_multi_party(
        self,
        barrier: ExecutionBarrier,
        context: dict,
    ) -> tuple[bool, str]:
        """Handle multi-party signoff barrier."""
        if self._notification_handler and barrier.approvers:
            await self._notification_handler(
                type="multi_party_signoff",
                approvers=barrier.approvers,
                context=context,
            )

        self._pending_barriers[barrier.barrier_id] = barrier

        return False, f"waiting for multi-party signoff from {len(barrier.approvers)} parties"

    async def _handle_external(
        self,
        barrier: ExecutionBarrier,
        context: dict,
    ) -> tuple[bool, str]:
        """Handle external verification barrier."""
        # External verification typically requires async callback
        self._pending_barriers[barrier.barrier_id] = barrier

        return False, "waiting for external verification"

    def _is_resolved(self, barrier: ExecutionBarrier) -> bool:
        """Check if barrier has been resolved."""
        # Check if approvers have all approved
        if barrier.type in ("human_approval", "multi_party_signoff"):
            # In a real system, would track individual approvals
            # For now, just check if barrier has been in pending too long
            return False

        return False

    async def resolve(
        self,
        barrier_id: str,
        approved: bool,
        approver_id: str | None = None,
        metadata: dict | None = None,
    ) -> bool:
        """
        Resolve a pending barrier.

        Args:
            barrier_id: Barrier ID to resolve
            approved: Whether approved
            approver_id: Who approved/rejected
            metadata: Additional resolution data

        Returns:
            True if resolved
        """
        if barrier_id not in self._pending_barriers:
            return False

        barrier = self._pending_barriers[barrier_id]

        if approved:
            del self._pending_barriers[barrier_id]
            return True
        else:
            # Rejection - barrier remains but should trigger fallback
            del self._pending_barriers[barrier_id]
            return True

    async def handle_timeout(self, barrier_id: str) -> str:
        """
        Handle barrier timeout.

        Args:
            barrier_id: Barrier that timed out

        Returns:
            Fallback action: 'skip' | 'abort' | 'compensate'
        """
        if barrier_id not in self._pending_barriers:
            return "abort"

        barrier = self._pending_barriers[barrier_id]
        del self._pending_barriers[barrier_id]

        return barrier.fallback
