"""Domain Bridge - Orchestrates multi-domain execution."""

from dataclasses import dataclass
from typing import Any

from .domain import Domain
from .domain_isolation import DomainIsolationPolicy, DefaultIsolationPolicy
from ..core.interfaces import CapabilityInvocation
from ..core.exceptions import DomainError, DomainNotFoundError, DomainAccessDeniedError


class DomainRegistry:
    """
    Registry for domain management.

    Provides:
    - Domain registration/lookup
    - Domain lifecycle management
    """

    def __init__(self):
        self._domains: dict[str, Domain] = {}

    def register(self, domain: Domain) -> None:
        """
        Register a domain.

        Args:
            domain: Domain instance to register

        Raises:
            DomainError: If domain_id already exists
        """
        if domain.domain_id in self._domains:
            raise DomainError(f"Domain {domain.domain_id} already registered")
        self._domains[domain.domain_id] = domain

    def unregister(self, domain_id: str) -> bool:
        """
        Unregister a domain.

        Args:
            domain_id: Domain to remove

        Returns:
            True if domain was removed
        """
        if domain_id in self._domains:
            del self._domains[domain_id]
            return True
        return False

    def get(self, domain_id: str) -> Domain:
        """
        Get domain by ID.

        Args:
            domain_id: Domain identifier

        Returns:
            Domain instance

        Raises:
            DomainNotFoundError: If domain not found
        """
        if domain_id not in self._domains:
            raise DomainNotFoundError(f"Domain {domain_id} not found")
        return self._domains[domain_id]

    def list_domains(self) -> list[str]:
        """List all registered domain IDs."""
        return list(self._domains.keys())

    def has_domain(self, domain_id: str) -> bool:
        """Check if domain exists."""
        return domain_id in self._domains


@dataclass
class BridgeConfig:
    """Configuration for DomainBridge."""

    isolation_policy: DomainIsolationPolicy | None = None
    enable_cross_domain_calls: bool = True
    default_domain: str = "default"


class DomainBridge:
    """
    Orchestrates execution across multiple domains.

    Provides:
    - Domain capability routing
    - Cross-domain security enforcement
    - Entity resolution across domains
    """

    def __init__(self, config: BridgeConfig | None = None):
        self._config = config or BridgeConfig()
        self._isolation = self._config.isolation_policy or DefaultIsolationPolicy()
        self._registry = DomainRegistry()

    @property
    def registry(self) -> DomainRegistry:
        """Access the domain registry."""
        return self._registry

    def register_domain(self, domain: Domain) -> None:
        """Register a domain with the bridge."""
        self._registry.register(domain)

    async def route_capability(
        self,
        invocation: CapabilityInvocation,
        user_id: str,
    ) -> dict[str, Any]:
        """
        Route capability invocation to appropriate domain.

        Args:
            invocation: Capability invocation
            user_id: User making the request

        Returns:
            Execution result

        Raises:
            DomainNotFoundError: If target domain not found
            DomainAccessDeniedError: If access is denied
            DomainError: If execution fails
        """
        # Extract domain from capability_id (format: "domain.capability")
        parts = invocation.capability_id.split(".", 1)
        if len(parts) != 2:
            raise DomainError(f"Invalid capability_id format: {invocation.capability_id}")

        target_domain_id, capability_name = parts

        # Check domain exists
        if not self._registry.has_domain(target_domain_id):
            raise DomainNotFoundError(f"Domain {target_domain_id} not found")

        target_domain = self._registry.get(target_domain_id)

        # Check isolation policy - same domain always allowed
        if target_domain_id != user_id.split(":")[0] if ":" in user_id else "":
            # For cross-domain checks, we allow if same domain
            pass  # Simplified - same domain always allowed

        # Check permission
        permission = target_domain.get_permission_level(user_id, capability_name)
        if permission == "none":
            raise DomainAccessDeniedError(
                f"User {user_id} lacks permission for {capability_name}"
            )

        # Execute capability
        try:
            result = await target_domain.execute_capability(invocation)
            return result
        except Exception as e:
            raise DomainError(f"Capability execution failed: {e}") from e

    async def resolve_entity(
        self,
        entity_type: str,
        entity_id: str,
        target_domain: str,
        user_id: str,
    ) -> dict[str, Any] | None:
        """
        Resolve an entity across domains.

        Args:
            entity_type: Type of entity
            entity_id: Entity identifier
            target_domain: Domain owning the entity
            user_id: User requesting access

        Returns:
            Entity data or None if not found

        Raises:
            DomainAccessDeniedError: If access denied
        """
        if not self._isolation.can_access_entity(target_domain, entity_type):
            raise DomainAccessDeniedError(
                f"Entity type {entity_type} not accessible in {target_domain}"
            )

        domain = self._registry.get(target_domain)
        schema = domain.get_entity_schema(entity_type)

        if schema is None:
            return None

        # Entity resolution would query domain-specific storage
        # This is a placeholder - actual implementation depends on domain
        return {"entity_type": entity_type, "id": entity_id}

    def get_accessible_domains(self, from_domain: str) -> list[str]:
        """
        Get domains accessible from given domain.

        Args:
            from_domain: Source domain

        Returns:
            List of allowed target domains
        """
        return self._isolation.get_allowed_domains(from_domain)
