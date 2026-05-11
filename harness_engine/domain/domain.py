"""Domain definition."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from ..core.interfaces import Capability, CapabilityInvocation


@dataclass
class DomainCapability:
    """A capability exposed by a domain."""

    capability_id: str
    name: str
    description: str
    parameters: dict[str, Any]
    output_schema: dict[str, Any]
    requires_permission: str | None = None


class Domain(ABC):
    """
    Base class for domain implementations.

    Each domain provides:
    - Specific business capabilities
    - Entity schemas
    - Permission models
    """

    def __init__(self, domain_id: str, name: str, version: str = "1.0"):
        self._domain_id = domain_id
        self._name = name
        self._version = version
        self._capabilities: dict[str, DomainCapability] = {}

    @property
    def domain_id(self) -> str:
        """Domain identifier."""
        return self._domain_id

    @property
    def name(self) -> str:
        """Domain name."""
        return self._name

    @property
    def version(self) -> str:
        """Domain version."""
        return self._version

    @property
    def capabilities(self) -> dict[str, DomainCapability]:
        """Domain capabilities."""
        return self._capabilities

    def register_capability(self, capability: DomainCapability) -> None:
        """Register a capability with the domain."""
        self._capabilities[capability.capability_id] = capability

    @abstractmethod
    async def execute_capability(
        self,
        invocation: CapabilityInvocation,
    ) -> dict[str, Any]:
        """
        Execute a capability.

        Args:
            invocation: Capability invocation details

        Returns:
            Execution result

        Raises:
            DomainError: If execution fails
        """
        ...

    @abstractmethod
    def validate_parameters(
        self,
        capability_id: str,
        parameters: dict[str, Any],
    ) -> list[str]:
        """
        Validate capability parameters.

        Args:
            capability_id: Capability to validate
            parameters: Parameters to validate

        Returns:
            List of validation errors (empty if valid)
        """
        ...

    @abstractmethod
    def get_permission_level(self, user_id: str, operation: str) -> str:
        """
        Get user permission level for an operation.

        Args:
            user_id: User identifier
            operation: Operation type

        Returns:
            Permission level: 'none', 'read', 'write', 'admin'
        """
        ...

    def get_entity_schema(self, entity_type: str) -> dict[str, Any] | None:
        """
        Get entity schema by type.

        Args:
            entity_type: Entity type identifier

        Returns:
            Entity schema or None if not found
        """
        return None
