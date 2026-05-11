"""State machine for execution lifecycle."""

from enum import Enum

from .interfaces import ExecutionStatus


class StateTransition:
    """Represents a valid state transition."""

    def __init__(self, from_status: ExecutionStatus, to_status: ExecutionStatus, guard: str = ""):
        self.from_status = from_status
        self.to_status = to_status
        self.guard = guard  # Optional guard condition description


class ExecutionStateMachine:
    """
    State machine for execution lifecycle.

    Manages valid state transitions and provides guards for critical operations.
    """

    # Define valid state transitions
    TRANSITIONS: list[StateTransition] = [
        # Normal execution flow
        StateTransition(ExecutionStatus.PENDING, ExecutionStatus.RUNNING),
        StateTransition(ExecutionStatus.RUNNING, ExecutionStatus.CHECKPOINT),
        StateTransition(ExecutionStatus.RUNNING, ExecutionStatus.WAITING_BARRIER),
        StateTransition(ExecutionStatus.CHECKPOINT, ExecutionStatus.RUNNING),
        StateTransition(ExecutionStatus.WAITING_BARRIER, ExecutionStatus.RUNNING),
        StateTransition(ExecutionStatus.RUNNING, ExecutionStatus.COMPLETED),

        # Error handling
        StateTransition(ExecutionStatus.RUNNING, ExecutionStatus.FAILED),
        StateTransition(ExecutionStatus.FAILED, ExecutionStatus.RETRY_EXHAUSTED),
        StateTransition(ExecutionStatus.RETRY_EXHAUSTED, ExecutionStatus.ROLLED_BACK),
        StateTransition(ExecutionStatus.FAILED, ExecutionStatus.NEEDS_INTERVENTION),
        StateTransition(ExecutionStatus.FAILED, ExecutionStatus.ROLLED_BACK),

        # Resume from checkpoint
        StateTransition(ExecutionStatus.PENDING, ExecutionStatus.RUNNING, "resume"),
    ]

    # Terminal states - no further transitions allowed
    TERMINAL_STATES = {
        ExecutionStatus.COMPLETED,
        ExecutionStatus.ROLLED_BACK,
        ExecutionStatus.NEEDS_INTERVENTION,
    }

    def __init__(self):
        self._transition_map: dict[ExecutionStatus, list[ExecutionStatus]] = {}
        self._build_transition_map()

    def _build_transition_map(self) -> None:
        """Build a lookup map for efficient transition checking."""
        for transition in self.TRANSITIONS:
            if transition.from_status not in self._transition_map:
                self._transition_map[transition.from_status] = []
            self._transition_map[transition.from_status].append(transition.to_status)

    def can_transition(self, from_status: ExecutionStatus, to_status: ExecutionStatus) -> bool:
        """
        Check if a transition from one status to another is valid.

        Args:
            from_status: Current status
            to_status: Target status

        Returns:
            True if transition is valid, False otherwise
        """
        if from_status in self.TERMINAL_STATES:
            return False

        allowed = self._transition_map.get(from_status, [])
        return to_status in allowed

    def get_allowed_transitions(self, from_status: ExecutionStatus) -> list[ExecutionStatus]:
        """
        Get all valid target statuses from a given status.

        Args:
            from_status: Current status

        Returns:
            List of valid target statuses
        """
        return self._transition_map.get(from_status, [])

    def is_terminal(self, status: ExecutionStatus) -> bool:
        """
        Check if a status is terminal (no further transitions possible).

        Args:
            status: Status to check

        Returns:
            True if terminal, False otherwise
        """
        return status in self.TERMINAL_STATES

    def transition(self, current_status: ExecutionStatus, target_status: ExecutionStatus) -> bool:
        """
        Attempt to transition to a new status.

        Args:
            current_status: Current status
            target_status: Target status

        Returns:
            True if transition succeeded

        Raises:
            ValueError: If transition is not valid
        """
        if not self.can_transition(current_status, target_status):
            raise ValueError(
                f"Invalid transition from {current_status.value} to {target_status.value}"
            )
        return True
