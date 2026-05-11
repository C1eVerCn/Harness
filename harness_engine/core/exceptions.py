"""Custom exceptions for Harness Engineering Framework."""


class HarnessError(Exception):
    """Base exception for Harness Framework."""
    pass


class InputProcessingError(HarnessError):
    """Error during input processing."""
    pass


class EntityExtractionError(HarnessError):
    """Error during entity extraction."""
    pass


class MemoryError(HarnessError):
    """Error in memory system."""
    pass


class EntityResolutionError(HarnessError):
    """Error resolving entity reference."""
    pass


class CapabilityError(HarnessError):
    """Error related to capability evaluation."""
    pass


class PermissionDeniedError(CapabilityError):
    """User lacks permission for an operation."""
    pass


class BarrierBlockedError(HarnessError):
    """Execution blocked by a barrier."""
    pass


class CheckpointError(HarnessError):
    """Error during checkpoint operations."""
    pass


class RecoveryError(HarnessError):
    """Error during execution recovery."""
    pass


class CompensatingActionError(HarnessError):
    """Error during compensating actions (rollback)."""
    pass


class OutputValidationError(HarnessError):
    """Output failed validation."""
    pass


class DomainError(HarnessError):
    """Error in domain bridge."""
    pass


class DomainNotFoundError(DomainError):
    """Requested domain not found."""
    pass


class DomainAccessDeniedError(DomainError):
    """User does not have access to the domain."""
    pass


class LLMError(HarnessError):
    """Error during LLM operations."""
    pass
