"""Retry policy for handling transient failures."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
import random


@dataclass
class RetryConfig:
    """Configuration for retry behavior."""

    max_attempts: int = 3
    base_delay_ms: float = 1000.0
    max_delay_ms: float = 30000.0
    exponential_base: float = 2.0
    jitter: float = 0.1  # Random jitter factor (0-1)


@dataclass
class RetryState:
    """Current state of retry attempts."""

    attempt_count: int = 0
    total_delay_ms: float = 0.0
    last_attempt_at: datetime | None = None
    next_attempt_at: datetime | None = None


class RetryPolicy:
    """
    Retry policy with exponential backoff and jitter.

    Used to handle transient failures in execution.
    """

    def __init__(self, config: RetryConfig | None = None):
        self._config = config or RetryConfig()

    @property
    def max_attempts(self) -> int:
        return self._config.max_attempts

    @property
    def config(self) -> RetryConfig:
        return self._config

    def should_retry(self, state: RetryState) -> bool:
        """
        Determine if another retry attempt should be made.

        Args:
            state: Current retry state

        Returns:
            True if retry should be attempted
        """
        return state.attempt_count < self._config.max_attempts

    def record_attempt(self, state: RetryState) -> None:
        """
        Record that an attempt was made.

        Args:
            state: Retry state to update
        """
        state.attempt_count += 1
        state.last_attempt_at = datetime.now()

        # Calculate delay with exponential backoff
        delay = self._calculate_delay(state.attempt_count)

        # Add jitter
        jitter_range = delay * self._config.jitter
        delay += random.uniform(-jitter_range, jitter_range)

        state.total_delay_ms += delay
        state.next_attempt_at = datetime.now() + timedelta(milliseconds=delay)

    def _calculate_delay(self, attempt: int) -> float:
        """
        Calculate delay for a given attempt number.

        Args:
            attempt: Attempt number (1-indexed)

        Returns:
            Delay in milliseconds
        """
        delay = self._config.base_delay_ms * (self._config.exponential_base ** (attempt - 1))
        return min(delay, self._config.max_delay_ms)

    def get_retry_info(self, state: RetryState) -> dict:
        """
        Get information about current retry state.

        Args:
            state: Retry state

        Returns:
            Dictionary with retry information
        """
        remaining = self._config.max_attempts - state.attempt_count
        return {
            "attempt_count": state.attempt_count,
            "remaining_attempts": remaining,
            "total_delay_ms": state.total_delay_ms,
            "should_retry": self.should_retry(state),
            "next_attempt_at": state.next_attempt_at,
        }
