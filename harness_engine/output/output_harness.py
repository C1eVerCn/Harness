"""Output Harness - Output validation, sanitization, and audit."""

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import uuid4

from ..core.interfaces import SafeOutput, ExecutionResult, ExecutionStatus
from ..core.exceptions import OutputValidationError


class Sanitizer:
    """
    Sanitizes output content.

    Removes or masks:
    - PII (Personally Identifiable Information)
    - Sensitive business data
    - Internal system information
    """

    def __init__(self, rules: dict[str, Any] | None = None):
        """
        Initialize sanitizer.

        Args:
            rules: Sanitization rules
        """
        self._rules = rules or {}
        self._pii_patterns = self._compile_pii_patterns()

    def _compile_pii_patterns(self) -> list[tuple[str, str]]:
        """Compile PII detection patterns."""
        patterns = [
            # Phone numbers
            (r"\b\d{3}[-.\s]?\d{3}[-.\s]?\d{4}\b", "[PHONE]"),
            # Email addresses
            (r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b", "[EMAIL]"),
            # ID numbers (generic pattern)
            (r"\bID[-:]?\d{6,}\b", "[ID]"),
            # Credit card patterns
            (r"\b\d{4}[-.\s]?\d{4}[-.\s]?\d{4}[-.\s]?\d{4}\b", "[CARD]"),
            # Chinese ID numbers
            (r"\b\d{17}[\dXx]\b", "[ID]"),
        ]
        return [(re.compile(p, re.IGNORECASE), replacement) for p, replacement in patterns]

    def sanitize(self, content: str) -> tuple[str, bool]:
        """
        Sanitize content.

        Args:
            content: Raw content

        Returns:
            Tuple of (sanitized_content, pii_detected)
        """
        pii_detected = False
        sanitized = content

        for pattern, replacement in self._pii_patterns:
            if pattern.search(sanitized):
                pii_detected = True
                sanitized = pattern.sub(replacement, sanitized)

        return sanitized, pii_detected

    def add_rule(self, pattern: str, replacement: str) -> None:
        """
        Add a sanitization rule.

        Args:
            pattern: Regex pattern
            replacement: Replacement string
        """
        compiled = re.compile(pattern, re.IGNORECASE)
        self._pii_patterns.append((compiled, replacement))


class ResultValidator:
    """
    Validates execution results.

    Checks:
    - Expected vs actual state
    - Required fields present
    - Data consistency
    """

    def __init__(self, validation_rules: dict[str, Any] | None = None):
        self._rules = validation_rules or {}

    def validate(
        self,
        result: ExecutionResult,
        expected_output: dict[str, Any] | None = None,
    ) -> list[str]:
        """
        Validate execution result.

        Args:
            result: Execution result to validate
            expected_output: Optional expected output for comparison

        Returns:
            List of validation error messages
        """
        errors = []

        # Check status
        if result.status == ExecutionStatus.FAILED:
            errors.append(f"Execution failed: {', '.join(result.errors)}")

        # Check required fields from rules
        required_fields = self._rules.get("required_fields", [])
        for field_name in required_fields:
            if not self._has_field(result, field_name):
                errors.append(f"required field '{field_name}' is missing")

        # Compare with expected output
        if expected_output:
            errors.extend(self._compare_output(result, expected_output))

        return errors

    def _has_field(self, result: ExecutionResult, field_name: str) -> bool:
        """Check if result has a field."""
        for output in result.step_outputs:
            if output.output and isinstance(output.output, dict):
                if field_name in output.output:
                    return True
        return False

    def _compare_output(
        self,
        result: ExecutionResult,
        expected: dict[str, Any],
    ) -> list[str]:
        """Compare result with expected output."""
        errors = []

        for key, expected_value in expected.items():
            # Find output containing this key
            found = False
            for output in result.step_outputs:
                if output.output and isinstance(output.output, dict):
                    if key in output.output:
                        found = True
                        if output.output[key] != expected_value:
                            errors.append(
                                f"field '{key}' mismatch: expected {expected_value}, "
                                f"got {output.output[key]}"
                            )
                        break

            if not found:
                errors.append(f"expected field '{key}' not found in output")

        return errors


@dataclass
class AuditEntry:
    """A single audit log entry."""

    audit_id: str
    plan_id: str
    timestamp: datetime
    action: str                          # 'executed', 'failed', 'barrier', 'output'
    user_id: str
    domain: str
    operation_type: str
    details: dict[str, Any]
    ip_address: str | None = None


class AuditLogger:
    """
    Logs execution events for audit trail.

    Provides immutable append-only audit logging.
    """

    def __init__(self, storage: callable):
        """
        Initialize audit logger.

        Args:
            storage: Storage function (e.g., Redis LPUSH, or database insert)
        """
        self._storage = storage

    async def log(
        self,
        plan_id: str,
        action: str,
        user_id: str,
        domain: str,
        operation_type: str,
        details: dict[str, Any],
        ip_address: str | None = None,
    ) -> str:
        """
        Log an audit entry.

        Args:
            plan_id: Execution plan ID
            action: Action type
            user_id: User who initiated
            domain: Domain
            operation_type: Type of operation
            details: Additional details
            ip_address: Optional IP address

        Returns:
            Audit entry ID
        """
        entry = AuditEntry(
            audit_id=str(uuid4()),
            plan_id=plan_id,
            timestamp=datetime.now(),
            action=action,
            user_id=user_id,
            domain=domain,
            operation_type=operation_type,
            details=details,
            ip_address=ip_address,
        )

        # Store entry
        await self._storage(entry)

        return entry.audit_id

    def log_execution_start(
        self,
        plan_id: str,
        user_id: str,
        domain: str,
        operation_type: str,
    ) -> str:
        """Log execution start."""
        return self.log(
            plan_id=plan_id,
            action="start",
            user_id=user_id,
            domain=domain,
            operation_type=operation_type,
            details={},
        )

    def log_execution_complete(
        self,
        plan_id: str,
        result: ExecutionResult,
    ) -> str:
        """Log execution completion."""
        return self.log(
            plan_id=plan_id,
            action="complete",
            user_id=result.metadata.get("user_id", ""),
            domain=result.metadata.get("domain", ""),
            operation_type=result.metadata.get("operation_type", ""),
            details={
                "status": result.status.value,
                "step_count": len(result.step_outputs),
            },
        )

    def log_execution_failure(
        self,
        plan_id: str,
        result: ExecutionResult,
    ) -> str:
        """Log execution failure."""
        return self.log(
            plan_id=plan_id,
            action="failure",
            user_id=result.metadata.get("user_id", ""),
            domain=result.metadata.get("domain", ""),
            operation_type=result.metadata.get("operation_type", ""),
            details={
                "status": result.status.value,
                "errors": result.errors,
            },
        )


@dataclass
class OutputHarnessConfig:
    """Configuration for Output Harness."""

    enable_validation: bool = True
    enable_sanitization: bool = True
    enable_audit: bool = True
    default_format: str = "text"         # markdown/json/text
    validation_rules: dict = None
    sanitization_rules: dict = None


class OutputHarness:
    """
    Output processing harness.

    Validates, sanitizes, and audits output.
    """

    def __init__(self, config: OutputHarnessConfig | None = None):
        self._config = config or OutputHarnessConfig()
        self._validator = ResultValidator(self._config.validation_rules)
        self._sanitizer = Sanitizer(self._config.sanitization_rules)
        self._audit: AuditLogger | None = None

    def set_audit_logger(self, audit_logger: AuditLogger) -> None:
        """Set audit logger."""
        self._audit = audit_logger

    async def process(
        self,
        result: ExecutionResult,
        raw_output: Any,
    ) -> SafeOutput:
        """
        Process execution result into safe output.

        Args:
            result: Execution result
            raw_output: Raw output content

        Returns:
            Safe output ready for user

        Raises:
            OutputValidationError: If validation fails
        """
        # Step 1: Validate result
        if self._config.enable_validation:
            errors = self._validator.validate(result)
            if errors:
                raise OutputValidationError(f"Result validation failed: {', '.join(errors)}")

        # Step 2: Format output
        formatted = self._format_output(raw_output, result)

        # Step 3: Sanitize output
        if self._config.enable_sanitization:
            sanitized, pii_detected = self._sanitizer.sanitize(formatted)
            formatted = sanitized
        else:
            pii_detected = False

        # Step 4: Create safe output
        safe_output = SafeOutput(
            content=formatted,
            format=self._config.default_format,
            source=self._determine_source(result),
            audit_id=result.audit_id,
            pii_detected=pii_detected,
            metadata={},
        )

        return safe_output

    def _format_output(self, raw_output: Any, result: ExecutionResult) -> str:
        """Format raw output based on configured format."""
        if isinstance(raw_output, str):
            return raw_output

        if self._config.default_format == "json":
            import json
            return json.dumps(raw_output, ensure_ascii=False)

        # Default to text
        if isinstance(raw_output, dict):
            lines = []
            for key, value in raw_output.items():
                lines.append(f"{key}: {value}")
            return "\n".join(lines)

        return str(raw_output)

    def _determine_source(self, result: ExecutionResult) -> str:
        """Determine the source of the output."""
        if result.metadata.get("from_cache"):
            return "cache"
        elif result.step_outputs:
            # Check if any step used LLM
            for output in result.step_outputs:
                if output.metadata.get("llm_used"):
                    return "llm"
        return "system_api"
