"""Checkpoint Manager - Redis-based checkpoint persistence for distributed recovery."""

from dataclasses import asdict
from datetime import datetime, timedelta
from typing import Any

from ..core.interfaces import Checkpoint, ExecutionStatus, ExecutionResult
from ..core.exceptions import CheckpointError, RecoveryError


class CheckpointManager:
    """
    Manages execution checkpoints in Redis.

    Provides:
    - Durable checkpoint storage
    - Distributed access (multiple instances can resume)
    - TTL-based automatic cleanup
    """

    def __init__(self, redis_client: Any, default_ttl_hours: int = 24):
        """
        Initialize checkpoint manager.

        Args:
            redis_client: Redis client instance
            default_ttl_hours: Default TTL for checkpoints
        """
        self._redis = redis_client
        self._ttl = timedelta(hours=default_ttl_hours)
        self._prefix = "harness:checkpoint:"

    def _key(self, plan_id: str) -> str:
        """Get Redis key for a plan."""
        return f"{self._prefix}{plan_id}"

    async def save(self, checkpoint: Checkpoint) -> None:
        """
        Save a checkpoint.

        Args:
            checkpoint: Checkpoint to save

        Raises:
            CheckpointError: If save fails
        """
        try:
            key = self._key(checkpoint.plan_id)

            # Calculate TTL
            ttl = self._ttl
            if checkpoint.expires_at:
                ttl = checkpoint.expires_at - datetime.now()
                if ttl.total_seconds() < 0:
                    ttl = timedelta(hours=1)  # Minimum 1 hour

            # Serialize checkpoint
            import json
            data = {
                "checkpoint_id": checkpoint.checkpoint_id,
                "plan_id": checkpoint.plan_id,
                "step_index": checkpoint.step_index,
                "status": checkpoint.status.value,
                "state": checkpoint.state,
                "step_outputs": checkpoint.step_outputs,
                "created_at": checkpoint.created_at.isoformat(),
                "expires_at": checkpoint.expires_at.isoformat() if checkpoint.expires_at else None,
            }

            # Save to Redis
            await self._redis.set(
                key,
                json.dumps(data),
                ex=int(ttl.total_seconds()),
            )

        except Exception as e:
            raise CheckpointError(f"Failed to save checkpoint: {e}") from e

    async def load(self, plan_id: str) -> Checkpoint | None:
        """
        Load a checkpoint.

        Args:
            plan_id: Plan ID to load

        Returns:
            Checkpoint if found, None otherwise

        Raises:
            CheckpointError: If load fails
        """
        try:
            key = self._key(plan_id)

            import json
            data = await self._redis.get(key)
            if not data:
                return None

            parsed = json.loads(data)

            return Checkpoint(
                checkpoint_id=parsed["checkpoint_id"],
                plan_id=parsed["plan_id"],
                step_index=parsed["step_index"],
                status=ExecutionStatus(parsed["status"]),
                state=parsed["state"],
                step_outputs=parsed["step_outputs"],
                created_at=datetime.fromisoformat(parsed["created_at"]),
                expires_at=datetime.fromisoformat(parsed["expires_at"]) if parsed["expires_at"] else None,
            )

        except CheckpointError:
            raise
        except Exception as e:
            raise CheckpointError(f"Failed to load checkpoint: {e}") from e

    async def delete(self, plan_id: str) -> bool:
        """
        Delete a checkpoint.

        Args:
            plan_id: Plan ID to delete

        Returns:
            True if deleted, False if not found
        """
        key = self._key(plan_id)
        result = await self._redis.delete(key)
        return result > 0

    async def exists(self, plan_id: str) -> bool:
        """
        Check if checkpoint exists.

        Args:
            plan_id: Plan ID to check

        Returns:
            True if exists
        """
        key = self._key(plan_id)
        return await self._redis.exists(key) > 0

    async def list_active(self, domain: str | None = None) -> list[str]:
        """
        List active plan IDs.

        Args:
            domain: Optional domain filter

        Returns:
            List of active plan IDs
        """
        pattern = f"{self._prefix}*"
        keys = []

        async for key in self._redis.scan_iter(match=pattern):
            keys.append(key.decode() if isinstance(key, bytes) else key)

        # Extract plan IDs
        plan_ids = [k.replace(self._prefix, "") for k in keys]
        return plan_ids


class RecoveryManager:
    """
    Manages execution recovery from checkpoints.

    Handles:
    - Loading execution state from checkpoint
    - Classifying failures (transient vs permanent)
    - Determining recovery strategy
    """

    def __init__(self, checkpoint_manager: CheckpointManager):
        self._checkpoint_manager = checkpoint_manager

    async def recover(
        self,
        plan_id: str,
    ) -> tuple[Checkpoint, ExecutionStatus] | None:
        """
        Recover execution from checkpoint.

        Args:
            plan_id: Plan ID to recover

        Returns:
            Tuple of (checkpoint, last status) if found

        Raises:
            RecoveryError: If recovery fails
        """
        checkpoint = await self._checkpoint_manager.load(plan_id)
        if not checkpoint:
            raise RecoveryError(f"No checkpoint found for plan {plan_id}")

        return checkpoint, checkpoint.status

    async def classify_failure(
        self,
        checkpoint: Checkpoint,
        error: str,
    ) -> str:
        """
        Classify a failure for recovery routing.

        Args:
            checkpoint: Current checkpoint
            error: Error message

        Returns:
            Failure type: 'transient' | 'permanent' | 'needs_intervention'
        """
        # Simple heuristic classification
        transient_patterns = [
            "timeout",
            "connection",
            "network",
            "temporary",
            "unavailable",
        ]

        permanent_patterns = [
            "not found",
            "invalid",
            "permission denied",
            "not authorized",
        ]

        error_lower = error.lower()

        for pattern in transient_patterns:
            if pattern in error_lower:
                return "transient"

        for pattern in permanent_patterns:
            if pattern in error_lower:
                return "permanent"

        return "needs_intervention"
