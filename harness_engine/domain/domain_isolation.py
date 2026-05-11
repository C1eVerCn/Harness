"""Domain isolation policies."""

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class IsolationLevel(Enum):
    """Domain isolation levels."""

    NONE = "none"           # No isolation - full cross-domain access
    SOFT = "soft"           # Logical separation, shared infra
    HARD = "hard"           # Strict isolation, separate resources


@dataclass
class DomainIsolationPolicy:
    """
    Security policy for domain isolation.

    Controls:
    - Data access between domains
    - Cross-domain capability invocation
    - Entity sharing boundaries
    """

    level: IsolationLevel = IsolationLevel.SOFT

    # Allowed cross-domain access patterns
    allowed_cross_domain_calls: dict[str, list[str]] = field(default_factory=dict)

    # Denied entity types (per domain)
    denied_entity_types: dict[str, list[str]] = field(default_factory=dict)

    # Audit cross-domain access
    audit_cross_domain: bool = True

    def can_access_domain(self, from_domain: str, to_domain: str) -> bool:
        """
        Check if cross-domain access is allowed.

        Args:
            from_domain: Source domain
            to_domain: Target domain

        Returns:
            True if access is allowed
        """
        if self.level == IsolationLevel.NONE:
            return True

        if self.level == IsolationLevel.HARD:
            return from_domain == to_domain

        # SOFT isolation - check explicit allowlist
        allowed = self.allowed_cross_domain_calls.get(from_domain, [])
        return to_domain in allowed

    def can_access_entity(self, domain: str, entity_type: str) -> bool:
        """
        Check if domain can access entity type.

        Args:
            domain: Domain requesting access
            entity_type: Type of entity

        Returns:
            True if access is allowed
        """
        denied = self.denied_entity_types.get(domain, [])
        return entity_type not in denied

    def get_allowed_domains(self, from_domain: str) -> list[str]:
        """
        Get list of domains accessible from given domain.

        Args:
            from_domain: Source domain

        Returns:
            List of allowed target domains
        """
        if self.level == IsolationLevel.NONE:
            return []  # All accessible, but we don't list them

        if self.level == IsolationLevel.HARD:
            return [from_domain]

        return self.allowed_cross_domain_calls.get(from_domain, [])


class DefaultIsolationPolicy(DomainIsolationPolicy):
    """Default hard isolation policy."""

    def __init__(self):
        super().__init__(level=IsolationLevel.HARD)
