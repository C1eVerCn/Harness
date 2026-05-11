"""Example Domain - Work Order Management."""

from dataclasses import dataclass
from typing import Any

from harness_engine.domain import Domain, DomainCapability
from harness_engine.core.interfaces import CapabilityInvocation
from harness_engine.core.exceptions import CapabilityError, PermissionDeniedError


@dataclass
class WorkOrder:
    """Work order entity."""
    id: str
    title: str
    status: str  # pending, approved, rejected, completed
    priority: str  # low, medium, high, urgent
    requester_id: str
    assignee_id: str | None
    description: str
    created_at: str
    updated_at: str


class WorkOrderDomain(Domain):
    """
    Work Order domain implementation.

    Provides:
    - WO-XXXX-XXXX format order queries
    - Approval workflows
    - Status transitions
    """

    def __init__(self):
        super().__init__(domain_id="work_order", name="Work Order Management")

        # Register capabilities
        self.register_capability(DomainCapability(
            capability_id="work_order.query",
            name="Query Work Order",
            description="Query work order by ID",
            parameters={"order_id": {"type": "string", "required": True}},
            output_schema={"id": "string", "status": "string"},
            requires_permission="read",
        ))

        self.register_capability(DomainCapability(
            capability_id="work_order.create",
            name="Create Work Order",
            description="Create a new work order",
            parameters={
                "title": {"type": "string", "required": True},
                "description": {"type": "string", "required": True},
                "priority": {"type": "string", "required": False},
            },
            output_schema={"id": "string", "status": "string"},
            requires_permission="write",
        ))

        self.register_capability(DomainCapability(
            capability_id="work_order.approve",
            name="Approve Work Order",
            description="Approve a pending work order",
            parameters={"order_id": {"type": "string", "required": True}},
            output_schema={"id": "string", "status": "string"},
            requires_permission="write",
        ))

        self.register_capability(DomainCapability(
            capability_id="work_order.reject",
            name="Reject Work Order",
            description="Reject a pending work order",
            parameters={"order_id": {"type": "string", "required": True}},
            output_schema={"id": "string", "status": "string"},
            requires_permission="write",
        ))

        # Mock data store
        self._orders: dict[str, WorkOrder] = {
            "WO-2025-0001": WorkOrder(
                id="WO-2025-0001",
                title="Fix production server",
                status="pending",
                priority="high",
                requester_id="user-001",
                assignee_id="tech-001",
                description="Production server experiencing intermittent outages",
                created_at="2025-01-15T10:00:00Z",
                updated_at="2025-01-15T10:00:00Z",
            ),
            "WO-2025-0002": WorkOrder(
                id="WO-2025-0002",
                title="Update documentation",
                status="approved",
                priority="low",
                requester_id="user-002",
                assignee_id=None,
                description="Update API documentation for v2.0",
                created_at="2025-01-14T09:00:00Z",
                updated_at="2025-01-15T14:30:00Z",
            ),
        }

        # Permission matrix: user_id -> operation -> level
        self._permissions: dict[str, dict[str, str]] = {
            "admin": {"*": "admin"},
            "manager": {"work_order.query": "read", "work_order.create": "write", "work_order.approve": "write", "work_order.reject": "write"},
            "user": {"work_order.query": "read", "work_order.create": "write"},
            "guest": {"work_order.query": "read"},
        }

    async def execute_capability(
        self,
        invocation: CapabilityInvocation,
    ) -> dict[str, Any]:
        """Execute a work order capability."""
        capability = invocation.capability_id.split(".")[-1]  # e.g., "query" from "work_order.query"
        params = invocation.parameters

        if capability == "query":
            return self._query_order(params.get("order_id"))
        elif capability == "create":
            return await self._create_order(
                title=params.get("title"),
                description=params.get("description"),
                priority=params.get("priority", "medium"),
                requester_id="unknown",
            )
        elif capability == "approve":
            return self._update_status(params.get("order_id"), "approved")
        elif capability == "reject":
            return self._update_status(params.get("order_id"), "rejected")
        else:
            raise CapabilityError(f"Unknown capability: {capability}")

    def _query_order(self, order_id: str | None) -> dict[str, Any]:
        """Query a work order by ID."""
        if not order_id:
            raise CapabilityError("order_id is required")

        order = self._orders.get(order_id)
        if not order:
            raise CapabilityError(f"Work order {order_id} not found")

        return {
            "id": order.id,
            "title": order.title,
            "status": order.status,
            "priority": order.priority,
            "requester_id": order.requester_id,
            "assignee_id": order.assignee_id,
            "description": order.description,
            "created_at": order.created_at,
            "updated_at": order.updated_at,
        }

    async def _create_order(
        self,
        title: str,
        description: str,
        priority: str,
        requester_id: str,
    ) -> dict[str, Any]:
        """Create a new work order."""
        import uuid
        order_id = f"WO-2025-{str(uuid.uuid4())[:4].upper()}"

        order = WorkOrder(
            id=order_id,
            title=title,
            description=description,
            status="pending",
            priority=priority,
            requester_id=requester_id,
            assignee_id=None,
            created_at="2025-01-15T10:00:00Z",
            updated_at="2025-01-15T10:00:00Z",
        )

        self._orders[order_id] = order

        return {"id": order_id, "status": "pending"}

    def _update_status(self, order_id: str, new_status: str) -> dict[str, Any]:
        """Update work order status."""
        order = self._orders.get(order_id)
        if not order:
            raise CapabilityError(f"Work order {order_id} not found")

        if order.status != "pending" and new_status in ["approved", "rejected"]:
            raise CapabilityError(f"Cannot {new_status} a non-pending order")

        order.status = new_status
        order.updated_at = "2025-01-15T10:00:00Z"

        return {"id": order_id, "status": new_status}

    def validate_parameters(
        self,
        capability_id: str,
        parameters: dict[str, Any],
    ) -> list[str]:
        """Validate capability parameters."""
        errors = []
        capability = self._capabilities.get(capability_id)

        if not capability:
            return [f"Unknown capability: {capability_id}"]

        for param_name, param_spec in capability.parameters.items():
            if param_spec.get("required") and param_name not in parameters:
                errors.append(f"Required parameter '{param_name}' is missing")

        return errors

    def get_permission_level(self, user_id: str, operation: str) -> str:
        """Get user permission level."""
        user_perms = self._permissions.get(user_id, {})
        return user_perms.get(operation, user_perms.get("*", "none"))

    def get_entity_schema(self, entity_type: str) -> dict[str, Any] | None:
        """Get entity schema."""
        schemas = {
            "work_order": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "title": {"type": "string"},
                    "status": {"type": "string", "enum": ["pending", "approved", "rejected", "completed"]},
                    "priority": {"type": "string", "enum": ["low", "medium", "high", "urgent"]},
                    "requester_id": {"type": "string"},
                    "assignee_id": {"type": "string"},
                    "description": {"type": "string"},
                },
            },
        }
        return schemas.get(entity_type)
