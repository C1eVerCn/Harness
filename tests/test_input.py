"""Tests for Input Harness."""

import pytest

from harness_engine.input import InputHarness, InputHarnessConfig, TextNormalizer, EntityExtractor
from harness_engine.core.exceptions import InputProcessingError


class TestTextNormalizer:
    """Tests for TextNormalizer."""

    def test_normalize_whitespace(self):
        """Test whitespace normalization."""
        normalizer = TextNormalizer()

        result = normalizer.normalize("帮我  查一下\n\n工单")
        assert result == "帮我 查一下 工单"

    def test_normalize_strip(self):
        """Test stripping whitespace."""
        normalizer = TextNormalizer()

        result = normalizer.normalize("  帮我查工单  ")
        assert result == "帮我查工单"


class TestEntityExtractor:
    """Tests for EntityExtractor."""

    def test_register_and_extract(self):
        """Test entity extraction."""
        extractor = EntityExtractor()
        extractor.register_pattern(r"WO-\d{4}-\d{4}", "order_id")
        extractor.register_pattern(r"EMP-\d{4}", "employee_id")

        entities = extractor.extract("帮我查WO-2025-0001，工单负责人是EMP-0001")

        assert len(entities) == 2
        assert entities[0].entity_type == "order_id"
        assert entities[0].raw_value == "WO-2025-0001"
        assert entities[1].entity_type == "employee_id"
        assert entities[1].raw_value == "EMP-0001"

    def test_no_match(self):
        """Test extraction with no match."""
        extractor = EntityExtractor()
        extractor.register_pattern(r"WO-\d{4}-\d{4}", "order_id")

        entities = extractor.extract("今天天气不错")
        assert len(entities) == 0


class TestInputHarness:
    """Tests for InputHarness."""

    @pytest.mark.asyncio
    async def test_process_basic(self):
        """Test basic input processing."""
        harness = InputHarness(InputHarnessConfig(enable_validation=False))
        harness.register_entity_pattern(r"WO-\d{4}-\d{4}", "order_id")

        result = await harness.process("帮我查WO-2025-0001")

        assert result.normalized_text == "帮我查WO-2025-0001"
        assert len(result.detected_entities) == 1
        assert result.detected_entities[0].entity_type == "order_id"

    @pytest.mark.asyncio
    async def test_process_empty(self):
        """Test processing empty input."""
        harness = InputHarness(InputHarnessConfig(enable_validation=False))

        result = await harness.process("   ")

        assert result.normalized_text == ""
