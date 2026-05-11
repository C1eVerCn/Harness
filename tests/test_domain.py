"""Tests for Domain Bridge."""

import pytest

from harness_engine.domain import DomainBridge, DomainRegistry, Domain
from harness_engine.domain.domain_isolation import IsolationLevel, DomainIsolationPolicy
from harness_engine.core.interfaces import CapabilityInvocation
from harness_engine.core.exceptions import DomainNotFoundError, DomainAccessDeniedError


class TestDomainRegistry:
    """Tests for DomainRegistry."""

    def test_register_and_get(self):
        """Test domain registration."""
        registry = DomainRegistry()

        class TestDomain(Domain):
            def __init__(self):
                super().__init__("test", "Test Domain")
            async def execute_capability(self, invocation):
                return {}
            def validate_parameters(self, capability_id, parameters):
                return []
            def get_permission_level(self, user_id, operation):
                return "read"

        domain = TestDomain()
        registry.register(domain)

        retrieved = registry.get("test")
        assert retrieved.domain_id == "test"

    def test_register_duplicate(self):
        """Test duplicate registration raises error."""
        from harness_engine.core.exceptions import DomainError

        registry = DomainRegistry()

        class TestDomain(Domain):
            def __init__(self):
                super().__init__("test", "Test Domain")
            async def execute_capability(self, invocation):
                return {}
            def validate_parameters(self, capability_id, parameters):
                return []
            def get_permission_level(self, user_id, operation):
                return "read"

        registry.register(TestDomain())

        with pytest.raises(DomainError):
            registry.register(TestDomain())

    def test_get_nonexistent(self):
        """Test getting nonexistent domain."""
        registry = DomainRegistry()

        with pytest.raises(DomainNotFoundError):
            registry.get("nonexistent")


class TestDomainIsolationPolicy:
    """Tests for DomainIsolationPolicy."""

    def test_hard_isolation_no_cross_domain(self):
        """Test hard isolation blocks cross-domain access."""
        policy = DomainIsolationPolicy(level=IsolationLevel.HARD)

        assert policy.can_access_domain("domain_a", "domain_a")
        assert not policy.can_access_domain("domain_a", "domain_b")

    def test_soft_isolation_with_allowlist(self):
        """Test soft isolation uses allowlist."""
        policy = DomainIsolationPolicy(
            level=IsolationLevel.SOFT,
            allowed_cross_domain_calls={"domain_a": ["domain_b"]},
        )

        assert policy.can_access_domain("domain_a", "domain_b")
        assert not policy.can_access_domain("domain_b", "domain_a")

    def test_none_isolation_allows_all(self):
        """Test none isolation allows all."""
        policy = DomainIsolationPolicy(level=IsolationLevel.NONE)

        assert policy.can_access_domain("domain_a", "domain_b")


class TestDomainBridge:
    """Tests for DomainBridge."""

    @pytest.mark.asyncio
    async def test_route_to_existing_domain(self):
        """Test routing capability to registered domain."""
        from examples import WorkOrderDomain

        bridge = DomainBridge()
        bridge.register_domain(WorkOrderDomain())

        invocation = CapabilityInvocation(
            capability_id="work_order.query",
            parameters={"order_id": "WO-2025-0001"},
        )

        result = await bridge.route_capability(invocation, user_id="admin")

        assert result["id"] == "WO-2025-0001"
        assert result["status"] == "pending"

    @pytest.mark.asyncio
    async def test_route_permission_denied(self):
        """Test routing denies unauthorized user."""
        from examples import WorkOrderDomain

        bridge = DomainBridge()
        bridge.register_domain(WorkOrderDomain())

        invocation = CapabilityInvocation(
            capability_id="work_order.approve",
            parameters={"order_id": "WO-2025-0001"},
        )

        with pytest.raises(DomainAccessDeniedError):
            await bridge.route_capability(invocation, user_id="guest")

    def test_get_accessible_domains(self):
        """Test getting accessible domains list."""
        bridge = DomainBridge()

        domains = bridge.get_accessible_domains("domain_a")
        assert isinstance(domains, list)
