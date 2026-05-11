"""Harness Engine - Main entry point for legal contract analysis."""

import os
from pathlib import Path
from typing import Any

# Auto-load .env
from dotenv import load_dotenv
load_dotenv(Path(__file__).parent / ".env")

from harness_engine.core.execution_controller import HarnessEngine, HarnessEngineConfig
from harness_engine.core.planner import Planner, PlannerConfig
from harness_engine.input import InputHarness, InputHarnessConfig
from harness_engine.memory import SessionMemoryStore, EntityResolver, PatternLearner
from harness_engine.domain import DomainBridge, DomainRegistry
from harness_engine.domain.domain_isolation import DefaultIsolationPolicy
from harness_engine.execution import CheckpointManager, BarrierController, RetryPolicy
from harness_engine.output import OutputHarness, OutputHarnessConfig, AuditLogger
from harness_engine.llm import MinimaxClient, MinimaxConfig, LLMClient, LLMConfig, LLMGateway
from harness_engine.adapters import FeishuAdapter, FeishuConfig


class HarnessEngineApp:
    """Harness Engine — wires all components, supports multiple domains and LLM backends."""

    def __init__(self, config: dict[str, Any] | None = None):
        self._config = config or self._load_env_config()
        self._engine: HarnessEngine | None = None
        self._feishu: FeishuAdapter | None = None
        self._llm_gateway: LLMGateway | None = None

    def _load_env_config(self) -> dict[str, Any]:
        return {
            "api_key": (
                os.getenv("DEEPSEEK_API_KEY")
                or os.getenv("CLAUDE_API_KEY") or os.getenv("ANTHROPIC_API_KEY")
                or os.getenv("OPENAI_API_KEY")
                or os.getenv("MINIMAX_API_KEY")
                or ""
            ),
            "llm_base_url": os.getenv("LLM_BASE_URL", ""),
            "llm_model": os.getenv("LLM_MODEL", ""),
            "ollama_host": os.getenv("OLLAMA_HOST", "http://localhost:11434/v1"),
            "ollama_model": os.getenv("OLLAMA_MODEL", "qwen2.5:14b"),
            "redis_url": os.getenv("REDIS_URL", ""),
            "feishu_app_id": os.getenv("FEISHU_APP_ID", ""),
            "feishu_app_secret": os.getenv("FEISHU_APP_SECRET", ""),
            "default_domain": os.getenv("DEFAULT_DOMAIN", "legal"),
            "session_ttl_minutes": int(os.getenv("SESSION_TTL_MINUTES", "30")),
        }

    def initialize(
        self,
        domain: str | None = None,
        register_legal_domain: bool = True,
    ) -> None:
        domain_name = domain or self._config["default_domain"]

        # LLM Gateway
        api_key = self._config["api_key"]
        if api_key:
            base_url = self._config["llm_base_url"]
            if not base_url:
                if os.getenv("MINIMAX_API_KEY") == api_key and not os.getenv("LLM_BASE_URL"):
                    base_url = "https://api.minimax.chat/v1"
                else:
                    base_url = "https://api.deepseek.com/v1"
            model = self._config["llm_model"] or "deepseek-chat"
            print(f"[Harness] LLM: {model} (cloud)")
            client = LLMClient(LLMConfig.openai_compatible(base_url, api_key, model))
        else:
            model = self._config["ollama_model"]
            host = self._config["ollama_host"]
            print(f"[Harness] LLM: {model} (local Ollama at {host})")
            cfg = LLMConfig.ollama(model)
            cfg.base_url = host
            client = LLMClient(cfg)

        self._llm_gateway = LLMGateway(client=client)

        # Memory
        session_store = SessionMemoryStore(
            default_ttl_minutes=self._config["session_ttl_minutes"]
        )
        entity_resolver = EntityResolver(session_store, self._llm_gateway)
        pattern_learner = PatternLearner()

        # Domain Bridge
        domain_bridge = DomainBridge()

        if register_legal_domain:
            from harness_engine.domain.legal_domain import LegalDomain
            legal_domain = LegalDomain()
            legal_domain.set_llm_gateway(self._llm_gateway)
            domain_bridge.register_domain(legal_domain)
            print("[Harness] Legal domain registered")

        # Execution
        barrier_controller = BarrierController()
        retry_policy = RetryPolicy()

        # Checkpoint (optional Redis)
        checkpoint_manager = None
        redis_url = self._config.get("redis_url")
        if redis_url:
            try:
                import redis.asyncio as redis
                redis_client = redis.from_url(redis_url)
                checkpoint_manager = CheckpointManager(redis_client)
                print("[Harness] Redis checkpoint enabled")
            except Exception as e:
                print(f"[Harness] Redis unavailable, checkpoints disabled: {e}")

        # Input / Output
        input_harness = InputHarness(InputHarnessConfig())
        output_harness = OutputHarness(OutputHarnessConfig())

        # Audit
        async def audit_storage(entry):
            print(f"AUDIT: {entry.action} - {entry.plan_id}")

        audit_logger = AuditLogger(audit_storage)

        # Planner
        planner_config = PlannerConfig(enable_llm_planning=True)
        planner = Planner(self._llm_gateway, pattern_learner, planner_config)

        # Engine
        engine_config = HarnessEngineConfig(
            enable_checkpoint=checkpoint_manager is not None,
            enable_barriers=True,
            enable_audit=True,
            default_domain=domain_name,
            session_ttl_minutes=self._config["session_ttl_minutes"],
        )

        self._engine = HarnessEngine(
            input_harness=input_harness,
            domain_bridge=domain_bridge,
            output_harness=output_harness,
            session_store=session_store,
            entity_resolver=entity_resolver,
            pattern_learner=pattern_learner,
            checkpoint_manager=checkpoint_manager,
            barrier_controller=barrier_controller,
            config=engine_config,
        )
        self._engine.set_audit_logger(audit_logger)

        print("[Harness] Engine initialized successfully")

    async def execute(self, raw_input: str, user_id: str, domain: str | None = None) -> Any:
        if not self._engine:
            self.initialize()
        return await self._engine.execute(raw_input, user_id, domain)

    async def close(self) -> None:
        if self._llm_gateway:
            await self._llm_gateway.close()


async def main():
    app = HarnessEngineApp()
    app.initialize()

    result = await app.execute(
        "analyze contract for risks",
        user_id="lawyer",
    )
    print(f"Result: {result.content}")


if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
