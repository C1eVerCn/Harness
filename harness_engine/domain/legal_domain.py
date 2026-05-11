"""Legal Domain - Contract analysis capabilities."""

from dataclasses import dataclass, field
from typing import Any

from .domain import Domain, DomainCapability
from ..core.interfaces import CapabilityInvocation
from ..core.exceptions import DomainError


LEGAL_SYSTEM_PROMPT = """You are a senior legal contract analyst at a top-tier law firm. You review contracts in Chinese and English with precision and thoroughness.

Guidelines:
1. Identify clauses by their legal function, not just keywords
2. Flag risks with severity (high/medium/low) and explain WHY it's risky
3. For high-risk clauses, note the specific legal consequence
4. Be concise but complete — every clause type in the request must be addressed
5. Use structured output when requested"""

RISK_IDENTIFICATION_PROMPT = """Analyze the following contract for risky or unfavorable clauses.

For each risk found, provide:
- clause_title: the name/type of the clause
- severity: one of "high", "medium", "low"
- location: approximate location in the contract (section number or quote the key sentence)
- risk_description: why this clause is risky to the signing party
- suggestion: recommended modification or negotiation strategy

Pay special attention to:
- Unilateral termination rights
- Disproportionate liquidated damages
- Automatic renewal with short cancellation windows
- Broad confidentiality or non-compete obligations
- Unfavorable dispute resolution (arbitration in distant jurisdiction)
- Unlimited liability clauses
- IP assignment clauses that are too broad

Contract text:
{contract_text}"""

CLAUSE_EXTRACTION_PROMPT = """Extract the following clause types from the contract below.

For each clause type requested, extract:
- clause_type: the type name
- found: true/false
- content: the full text of the clause (if found)
- summary: a 1-2 sentence summary in Chinese (if found)
- key_details: specific dates, amounts, percentages mentioned (if found)

Requested clause types: {clause_types}

Contract text:
{contract_text}"""

SUMMARY_PROMPT = """Create a structured summary of the following contract in Chinese.

Include:
1. 合同基本信息 (parties, date, subject matter)
2. 主要条款概要 (key clauses with brief descriptions)
3. 关键数据 (amounts, deadlines, durations)
4. 注意事项 (notable or unusual provisions worth attention)

Contract text:
{contract_text}"""

COMPARE_PROMPT = """Compare the following two contracts and identify all differences.

Analyze:
1. Party information differences
2. Clause additions, removals, or modifications
3. Numerical differences (amounts, dates, percentages)
4. Risk profile changes (does version B add or remove risk vs version A)

For each difference found, specify:
- section: what part of the contract
- type: "added", "removed", "modified", "numerical_change"
- description: what changed
- impact: practical consequence of the change (if significant)

=== CONTRACT A ===
{contract_a}

=== CONTRACT B ===
{contract_b}"""


class LegalDomain(Domain):
    """
    Domain for legal contract analysis.

    Capabilities:
    - legal.extract_clauses: Extract specific clause types from a contract
    - legal.identify_risks: Identify risky or unfavorable clauses
    - legal.summarize: Create a structured contract summary
    - legal.compare: Compare two contract versions
    """

    def __init__(self, llm_gateway=None):
        super().__init__(
            domain_id="legal",
            name="Legal Contract Analysis",
            version="1.0",
        )
        self._llm = llm_gateway

        self._permissions = {
            "lawyer": {"*": "admin"},
            "paralegal": {"legal.*": "write"},
            "user": {
                "legal.extract_clauses": "read",
                "legal.identify_risks": "read",
                "legal.summarize": "read",
                "legal.compare": "read",
            },
        }

        self._register_capabilities()

    def set_llm_gateway(self, gateway) -> None:
        self._llm = gateway

    def _register_capabilities(self) -> None:
        self.register_capability(DomainCapability(
            capability_id="legal.extract_clauses",
            name="Extract Clauses",
            description="Extract specific clause types from a contract (e.g. breach, payment, IP)",
            parameters={
                "contract_text": {"type": "string", "required": True},
                "clause_types": {"type": "array", "required": True},
            },
            output_schema={"type": "object"},
            requires_permission="read",
        ))

        self.register_capability(DomainCapability(
            capability_id="legal.identify_risks",
            name="Identify Risks",
            description="Identify risky or unfavorable clauses with severity ratings",
            parameters={
                "contract_text": {"type": "string", "required": True},
            },
            output_schema={"type": "object"},
            requires_permission="read",
        ))

        self.register_capability(DomainCapability(
            capability_id="legal.summarize",
            name="Summarize Contract",
            description="Create a structured summary of a contract in Chinese",
            parameters={
                "contract_text": {"type": "string", "required": True},
            },
            output_schema={"type": "object"},
            requires_permission="read",
        ))

        self.register_capability(DomainCapability(
            capability_id="legal.compare",
            name="Compare Contracts",
            description="Compare two contract versions and identify all differences",
            parameters={
                "contract_a": {"type": "string", "required": True},
                "contract_b": {"type": "string", "required": True},
            },
            output_schema={"type": "object"},
            requires_permission="read",
        ))

    async def execute_capability(
        self,
        invocation: CapabilityInvocation,
    ) -> dict[str, Any]:
        if not self._llm:
            raise DomainError("LLM gateway not configured for LegalDomain")

        cap_id = invocation.capability_id
        params = invocation.parameters

        if cap_id == "legal.identify_risks":
            return await self._identify_risks(params)
        elif cap_id == "legal.extract_clauses":
            return await self._extract_clauses(params)
        elif cap_id == "legal.summarize":
            return await self._summarize(params)
        elif cap_id == "legal.compare":
            return await self._compare(params)
        else:
            raise DomainError(f"Unknown capability: {cap_id}")

    async def _identify_risks(self, params: dict) -> dict:
        contract_text = params["contract_text"]
        prompt = RISK_IDENTIFICATION_PROMPT.format(contract_text=contract_text)
        response = await self._llm.complete(prompt, system_prompt=LEGAL_SYSTEM_PROMPT)
        return {"risks": response, "raw_output": response}

    async def _extract_clauses(self, params: dict) -> dict:
        contract_text = params["contract_text"]
        clause_types = ", ".join(params.get("clause_types", []))
        prompt = CLAUSE_EXTRACTION_PROMPT.format(
            contract_text=contract_text,
            clause_types=clause_types,
        )
        response = await self._llm.complete(prompt, system_prompt=LEGAL_SYSTEM_PROMPT)
        return {"clauses": response, "raw_output": response}

    async def _summarize(self, params: dict) -> dict:
        contract_text = params["contract_text"]
        prompt = SUMMARY_PROMPT.format(contract_text=contract_text)
        response = await self._llm.complete(prompt, system_prompt=LEGAL_SYSTEM_PROMPT)
        return {"summary": response, "raw_output": response}

    async def _compare(self, params: dict) -> dict:
        contract_a = params["contract_a"]
        contract_b = params["contract_b"]
        prompt = COMPARE_PROMPT.format(
            contract_a=contract_a,
            contract_b=contract_b,
        )
        response = await self._llm.complete(prompt, system_prompt=LEGAL_SYSTEM_PROMPT)
        return {"comparison": response, "raw_output": response}

    def validate_parameters(
        self,
        capability_id: str,
        parameters: dict[str, Any],
    ) -> list[str]:
        errors = []

        if capability_id in ("legal.identify_risks", "legal.summarize"):
            if not parameters.get("contract_text", "").strip():
                errors.append("contract_text is required and must not be empty")

        elif capability_id == "legal.extract_clauses":
            if not parameters.get("contract_text", "").strip():
                errors.append("contract_text is required")
            if not parameters.get("clause_types"):
                errors.append("clause_types is required")

        elif capability_id == "legal.compare":
            if not parameters.get("contract_a", "").strip():
                errors.append("contract_a is required")
            if not parameters.get("contract_b", "").strip():
                errors.append("contract_b is required")

        return errors

    def get_permission_level(self, user_id: str, operation: str) -> str:
        role = self._get_user_role(user_id)
        role_perms = self._permissions.get(role, {})

        if "*" in role_perms:
            return role_perms["*"]

        for pattern, level in role_perms.items():
            if pattern.endswith("*"):
                prefix = pattern[:-1]
                if operation.startswith(prefix):
                    return level
            elif pattern == operation:
                return level

        return "none"

    def _get_user_role(self, user_id: str) -> str:
        if user_id in ("lawyer", "senior_lawyer"):
            return "lawyer"
        if user_id in ("paralegal", "intern"):
            return "paralegal"
        return "user"
