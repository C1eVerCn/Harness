"""Input Harness - Text normalization, entity extraction, desensitization, and validation."""

import re
from dataclasses import dataclass, field
from typing import Any

from ..core.interfaces import StructuredInput, ExtractedEntity
from ..core.exceptions import InputProcessingError


class InputDesensitizer:
    """
    Desensitizes input text before it reaches the LLM.

    Replaces PII and sensitive identifiers with placeholders.
    Maintains a reverse mapping for optional restoration in output.
    """

    def __init__(self):
        self._mapping: dict[str, str] = {}
        self._reverse_mapping: dict[str, str] = {}

    @property
    def reverse_mapping(self) -> dict[str, str]:
        return self._reverse_mapping

    def desensitize(self, text: str) -> str:
        self._mapping.clear()
        self._reverse_mapping.clear()
        result = text

        result = self._replace_company_names(result)
        result = self._replace_person_names(result)
        result = self._replace_id_numbers(result)
        result = self._replace_phone_numbers(result)
        result = self._replace_emails(result)
        result = self._replace_bank_accounts(result)

        return result

    def _replace_company_names(self, text: str) -> str:
        suffixes = r"(?:有限(?:责任)?公司|股份(?:有限)?公司|集团(?:有限公司)?|合伙企[业事]|有限责任合伙|事务所)"
        pattern = re.compile(
            r"(?:[一-鿿]{2,20}" + suffixes + r")"
            r"|(?:[一-鿿]{2,20}(?:集团|控股|投资))",
        )

        party_labels = ["[甲方]", "[乙方]", "[丙方]", "[第三方]"]
        idx = 0

        def replace(m):
            nonlocal idx
            original = m.group().strip()
            if original not in self._mapping:
                replacement = party_labels[min(idx, len(party_labels) - 1)]
                self._mapping[original] = replacement
                self._reverse_mapping[replacement] = original
                idx += 1
            return self._mapping[original]

        return pattern.sub(replace, text)

    def _replace_person_names(self, text: str) -> str:
        prefix = r"(?:甲方代表|乙方代表|丙方代表|甲方|乙方|丙方|法定代表人|授权代表|联系人|负责人|受托人|委托人)"
        pattern = re.compile(prefix + r"[：:]\s*[一-鿿]{2,4}")
        person_labels = ["[当事人A]", "[当事人B]", "[当事人C]", "[当事人D]", "[当事人E]"]
        idx = 0

        def replace(m):
            nonlocal idx
            original = m.group()
            if original not in self._mapping:
                replacement = person_labels[min(idx, len(person_labels) - 1)]
                self._mapping[original] = replacement
                self._reverse_mapping[replacement] = original
                idx += 1
            return self._mapping[original]

        return pattern.sub(replace, text)

    def _replace_id_numbers(self, text: str) -> str:
        return re.sub(r"\b\d{15}(?:\d{2}[\dXx])?\b", "[证件号]", text)

    def _replace_phone_numbers(self, text: str) -> str:
        return re.sub(r"\b1[3-9]\d{9}\b", "[联系方式]", text)

    def _replace_emails(self, text: str) -> str:
        return re.sub(
            r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b",
            "[邮箱]",
            text,
        )

    def _replace_bank_accounts(self, text: str) -> str:
        return re.sub(r"\b\d{16,19}\b", "[银行账号]", text)

    def restore(self, text: str) -> str:
        """Restore original values in output text."""
        result = text
        for placeholder, original in self._reverse_mapping.items():
            result = result.replace(placeholder, original)
        return result


class TextNormalizer:
    """
    Normalizes raw text input.

    Handles UTF-8 normalization, whitespace, and basic text cleanup.
    """

    def normalize(self, text: str) -> str:
        """
        Normalize input text.

        Args:
            text: Raw input text

        Returns:
            Normalized text
        """
        if not text:
            return ""

        # Strip whitespace
        text = text.strip()

        # Normalize whitespace (replace multiple spaces/newlines with single)
        import re
        text = re.sub(r'\s+', ' ', text)

        return text


class EntityExtractor:
    """
    Extracts entities from normalized text.

    Uses patterns and optionally LLM for disambiguation.
    """

    def __init__(self):
        self._patterns: list[tuple[str, str]] = []  # (pattern, entity_type)

    def register_pattern(self, pattern: str, entity_type: str) -> None:
        """
        Register a regex pattern for entity extraction.

        Args:
            pattern: Regex pattern
            entity_type: Type to assign to matches
        """
        import re
        compiled = re.compile(pattern, re.IGNORECASE | re.UNICODE)
        self._patterns.append((compiled, entity_type))

    def extract(self, text: str) -> list[ExtractedEntity]:
        """
        Extract entities from text.

        Args:
            text: Normalized text

        Returns:
            List of extracted entities
        """
        entities = []

        for pattern, entity_type in self._patterns:
            for match in pattern.finditer(text):
                entity = ExtractedEntity(
                    entity_type=entity_type,
                    raw_value=match.group(),
                    confidence=1.0,
                    metadata={"match_start": match.start(), "match_end": match.end()},
                )
                entities.append(entity)

        return entities


class InputValidator:
    """
    Validates structured input.

    Checks required fields, types, and domain-specific rules.
    """

    def __init__(self, schema: dict[str, Any] | None = None):
        self._schema = schema or {}

    def validate(self, input_data: StructuredInput) -> list[str]:
        """
        Validate input data.

        Args:
            input_data: Structured input to validate

        Returns:
            List of validation error messages (empty if valid)
        """
        errors = []

        # Check operation type
        if not input_data.operation_type:
            errors.append("operation_type is required")

        # Check confidence
        if input_data.confidence < 0 or input_data.confidence > 1:
            errors.append("confidence must be between 0 and 1")

        # Check schema-defined requirements
        required_fields = self._schema.get("required_fields", [])
        for field_name in required_fields:
            if field_name not in input_data.parameters:
                errors.append(f"required field '{field_name}' is missing")

        return errors


@dataclass
class InputHarnessConfig:
    """Configuration for Input Harness."""

    enable_normalization: bool = True
    enable_entity_extraction: bool = True
    enable_validation: bool = True
    schema: dict[str, Any] = field(default_factory=dict)


class InputHarness:
    """
    Input processing harness.

    Normalizes text, extracts entities, and validates input.
    """

    def __init__(self, config: InputHarnessConfig | None = None):
        self._config = config or InputHarnessConfig()
        self._normalizer = TextNormalizer()
        self._extractor = EntityExtractor()
        self._validator = InputValidator(self._config.schema)

    def register_entity_pattern(self, pattern: str, entity_type: str) -> None:
        """
        Register an entity extraction pattern.

        Args:
            pattern: Regex pattern
            entity_type: Entity type to assign
        """
        self._extractor.register_pattern(pattern, entity_type)

    async def process(self, raw_text: str) -> StructuredInput:
        """
        Process raw input text into structured input.

        Args:
            raw_text: Raw user input

        Returns:
            Structured input ready for Domain Bridge

        Raises:
            InputProcessingError: If processing fails
        """
        try:
            # Step 1: Normalize
            normalized = raw_text
            if self._config.enable_normalization:
                normalized = self._normalizer.normalize(raw_text)

            # Step 2: Extract entities
            entities = []
            if self._config.enable_entity_extraction:
                entities = self._extractor.extract(normalized)

            # Step 3: Create structured input
            structured = StructuredInput(
                raw_text=raw_text,
                normalized_text=normalized,
                detected_entities=entities,
                metadata={},
            )

            # Step 4: Validate
            if self._config.enable_validation:
                errors = self._validator.validate(structured)
                if errors:
                    raise InputProcessingError(f"Validation failed: {', '.join(errors)}")

            return structured

        except InputProcessingError:
            raise
        except Exception as e:
            raise InputProcessingError(f"Input processing failed: {e}") from e
