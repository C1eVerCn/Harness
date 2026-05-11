# Harness Engineering Framework - 完整实现计划

## 背景与目标

**目标**：构建一个半通用的 Harness Engineering 框架，实现"一条命令 AI 自动运行到完成并正确输出"

**核心原则**：
- 在 AI 周围建立护栏（Harness），而不是控制 AI 本身
- 支持多领域，但每个领域隔离
- "运行到完成"——通过断点续跑、错误恢复、补偿机制保证执行完成
- 记忆系统支持上下文理解、实体消解、模式学习

**与 business_flow_engine 的关系**：完全重写

---

## 技术选型

| 组件 | 选型 | 理由 |
|------|------|------|
| 向量数据库 | Qdrant Cloud (免费1GB) / Chroma (本地开发) | 分布式支持，开源友好 |
| 小模型 | Minimax API (云端) | 个人开发者可负担 |
| Checkpoint 存储 | Redis | 天然支持分布式 |
| 主语言 | Python | 快速迭代，生态丰富 |
| 异步框架 | asyncio | 适配现有架构 |

---

## 架构总览

```
┌─────────────────────────────────────────────────────────────────────┐
│                         User Input                                  │
└─────────────────────────────┬───────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────────┐
│                      INPUT HARNESS                                  │
│  Text Normalizer → Entity Extractor → Input Validator               │
│                            ↑                                         │
│                            │ 读取记忆                                │
└─────────────────────────────┼───────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────────┐
│                      MEMORY SYSTEM                                   │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────────────────────┐  │
│  │  Session    │  │   User      │  │      Domain                │  │
│  │  Memory     │  │   Memory    │  │      Memory                │  │
│  │  (内存)      │  │  (向量DB)   │  │      (向量DB+隔离)          │  │
│  └─────────────┘  └─────────────┘  └─────────────────────────────┘  │
│                            ↑                                         │
│  ┌───────────────────────────────────────────────────────────────┐  │
│  │              Entity Resolution Layer                          │  │
│  │              Pattern Learning Layer                            │  │
│  └───────────────────────────────────────────────────────────────┘  │
└─────────────────────────────┬───────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────────┐
│                      DOMAIN BRIDGE                                   │
│  Capability Mapper → Permission Resolver → Execution Plan           │
└─────────────────────────────┬───────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────────┐
│                      EXECUTION HARNESS                               │
│  State Machine → Checkpoint Manager → Capability Evaluator         │
│  Barrier Controller → Retry Policy → Compensating Engine            │
│                            ↑                                         │
│                            │ 写入记忆                                │
└─────────────────────────────┼───────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────────┐
│                      OUTPUT HARNESS                                  │
│  Result Validator → Sanitizer → Audit Logger                        │
│                            ↑                                         │
│                            │ 写入记忆                                │
└─────────────────────────────┼───────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────────┐
│                      System Output                                  │
└─────────────────────────────────────────────────────────────────────┘
```

---

## 分层详细设计

### Layer 1: Input Harness（输入约束）

**职责**：将自然语言输入转换为结构化的执行计划

```
Raw Input → Text Normalizer → Entity Extractor → Input Validator → StructuredInput
```

**模块说明**：

| 模块 | 功能 | 关键实现 |
|------|------|----------|
| Text Normalizer | UTF-8规范化、空白处理、中文繁简转换 | 可配置转换规则 |
| Entity Extractor | 实体识别（正则 + 小模型兜底） | 规则优先，模型兜底 |
| Input Validator | Schema校验、必填检查、参数校验 | 领域相关的Schema定义 |

**StructuredInput 接口**：
```python
@dataclass
class StructuredInput:
    raw_text: str
    normalized_text: str
    detected_entities: list[ExtractedEntity]
    operation_type: str
    parameters: dict
    confidence: float
    metadata: dict
```

---

### Layer 2: Memory System（记忆系统）

**职责**：存储和管理会话、用户、领域的记忆，支持实体消解和模式学习

**存储分层**：
```
内存 (RAM)           → Session Memory（高速访问，会话结束时清理）
向量数据库 (Qdrant)  → User Memory / Domain Memory / Pattern DB
Redis               → Checkpoint 快照（分布式支持）
关系数据库 (可选)     → Entity Schema（结构化业务实体）
```

**子模块**：

| 子模块 | 功能 | 存储 |
|--------|------|------|
| Session Memory | 当前会话上下文、中间状态 | 内存 |
| User Memory | 用户偏好、历史操作、关系图 | 向量DB |
| Domain Memory | 领域公共知识、实体关系、错误案例 | 向量DB（隔离） |
| Pattern DB | 学习到的执行模式、错误模式 | 向量DB |
| Entity Resolver | 模糊指代消解（规则+小模型） | 规则内存，模型云端 |
| Pattern Learner | 从历史执行中学习模式 | 向量DB |

**遗忘机制**：
```python
@dataclass
class ForgettingPolicy:
    memory_type: str
    downgrade_threshold: float        # 活跃度低于此值降级
    delete_threshold: float            # 低于此值彻底删除
    max_age_session: timedelta        # 会话记忆最大存活
    max_age_user: timedelta          # 用户记忆最大存活
    allow_manual_persist: bool        # 允许手动保留
```

**Multi-Domain 隔离**：
```python
@dataclass
class Domain:
    id: str
    name: str
    isolation_level: str             # 'strict' | 'shared_patterns'

class DomainRegistry:
    """管理所有领域，确保隔离"""
    def register(self, domain: Domain)
    def can_access(self, user_id: str, domain_id: str) -> bool
```

---

### Layer 3: Domain Bridge（领域桥接）

**职责**：将领域特定的操作映射到通用能力系统

```
StructuredInput → Capability Mapper → Permission Resolver → ExecutionPlan
```

**核心概念**：

| 概念 | 说明 |
|------|------|
| Capability | 通用能力接口（entity.read, entity.create 等） |
| Domain Operation | 领域特定操作（"审批通过"） |
| Permission Matrix | 权限矩阵（谁能做什么） |

**Capability 接口**：
```python
@dataclass
class Capability:
    id: str                           # e.g., "entity.create"
    category: str                    # read/write/delete/execute
    pre_conditions: list[Condition]  # 前置条件
    post_conditions: list[Condition] # 后置条件
    reversible: bool                 # 是否可逆
    compensation_capability_id: str | None
```

**ExecutionPlan 接口**：
```python
@dataclass
class ExecutionPlan:
    plan_id: str
    capabilities: list[CapabilityInvocation]
    checkpoints: list[CheckpointDefinition]
    barriers: list[ExecutionBarrier]
    compensating_actions: list[CompensatingAction]
```

---

### Layer 4: Execution Harness（执行约束）

**职责**：确保执行在安全边界内，支持断点续跑和错误恢复

**状态转移**：
```
PENDING → RUNNING → CHECKPOINT → RUNNING → ... → COMPLETED
                ↓              ↓
              FAILED ← RETRY_EXHAUSTED
                ↓
           ROLLED_BACK
```

**模块说明**：

| 模块 | 功能 | 关键实现 |
|------|------|----------|
| State Machine | 追踪执行生命周期 | 确定状态转移 |
| Checkpoint Manager | 断点持久化，支持分布式恢复 | Redis，幂等写入 |
| Capability Evaluator | 检查操作是否允许 | 白名单 + 权限矩阵 |
| Barrier Controller | 拦截不可逆操作 | 人工审批/多方签署 |
| Retry Policy | 处理瞬时失败 | 指数退避 + jitter |
| Compensating Engine | 执行回滚 | 逆向操作链 |

**Checkpoint 接口**：
```python
@dataclass
class Checkpoint:
    checkpoint_id: str
    plan_id: str
    step_index: int
    state: ExecutionContext
    created_at: datetime
    expires_at: datetime
```

**Barrier 接口**：
```python
@dataclass
class ExecutionBarrier:
    type: str                         # 'human_approval' | 'multi_party_signoff'
    blocking: bool
    timeout_seconds: int
    fallback: str                     # 'skip' | 'abort' | 'compensate'
```

---

### Layer 5: Output Harness（输出约束）

**职责**：确保输出正确、可审计、安全

**模块说明**：

| 模块 | 功能 | 可扩展点 |
|------|------|----------|
| Result Validator | 对比实际vs预期状态 | 验证规则 |
| Sanitizer | 过滤PII、敏感信息 | 敏感字段配置 |
| Audit Logger | 不可变执行日志 | 审计内容 |

**SafeOutput 接口**：
```python
@dataclass
class SafeOutput:
    content: str                       # 清洗后的内容
    format: str                       # markdown/json/text
    source: str                        # 数据来源（系统API）
    audit_id: str                     # 关联审计记录
```

---

## 项目结构

```
/Users/chris/Harness/
├── harness_engine/                    # 主框架
│   ├── core/
│   │   ├── interfaces.py             # 核心数据结构
│   │   ├── execution_controller.py  # 主执行控制器
│   │   ├── state_machine.py          # 状态机
│   │   └── exceptions.py             # 异常定义
│   ├── input/
│   │   ├── text_normalizer.py
│   │   ├── entity_extractor.py
│   │   └── input_validator.py
│   ├── memory/
│   │   ├── session_memory.py         # 会话记忆（内存）
│   │   ├── user_memory.py           # 用户记忆（向量DB）
│   │   ├── domain_memory.py         # 领域记忆（向量DB+隔离）
│   │   ├── pattern_db.py            # 模式库
│   │   ├── entity_resolver.py       # 实体消解
│   │   ├── pattern_learner.py       # 模式学习
│   │   ├── forgetting.py            # 遗忘机制
│   │   └── memory_system.py          # 记忆系统主入口
│   ├── execution/
│   │   ├── checkpoint_manager.py     # 断点管理（Redis）
│   │   ├── capability_evaluator.py   # 能力评估
│   │   ├── barrier_controller.py     # 屏障控制
│   │   ├── retry_policy.py          # 重试策略
│   │   ├── compensating_engine.py   # 补偿引擎
│   │   └── execution_harness.py     # 执行约束主入口
│   ├── output/
│   │   ├── result_validator.py
│   │   ├── sanitizer.py
│   │   ├── audit_logger.py
│   │   └── output_harness.py        # 输出约束主入口
│   ├── domain/
│   │   ├── base.py                  # 领域插件基类
│   │   ├── capability_mapper.py    # 能力映射
│   │   ├── permission_resolver.py   # 权限解析
│   │   └── domain_registry.py       # 领域注册表
│   ├── adapters/                    # IM平台适配器
│   │   ├── base.py
│   │   ├── feishu.py
│   │   └── debug.py
│   ├── llm/                         # LLM集成
│   │   ├── base.py                 # LLM基类
│   │   └── minimax.py              # Minimax实现
│   ├── vector_store/                # 向量存储
│   │   ├── base.py
│   │   └── qdrant.py               # Qdrant实现
│   └── config/
│       └── examples/               # 配置示例
├── tests/                           # 测试
│   ├── test_input_harness.py
│   ├── test_memory_system.py
│   ├── test_execution_harness.py
│   ├── test_output_harness.py
│   └── test_integration.py
├── doc/                             # 文档（本文件）
│   └── README.md                    # 项目说明
├── examples/                        # 示例领域
│   └── approval/                     # 审批领域示例
└── pyproject.toml                    # 项目配置
```

---

## 实施计划

### Phase 1: 核心骨架（1-2周）

**目标**：定义接口、数据结构、主流程编排

**文件**：
- `core/interfaces.py` - 所有核心数据结构
- `core/state_machine.py` - 状态机定义
- `core/execution_controller.py` - 主控制器
- `core/exceptions.py` - 异常定义

**验证**：
```bash
python3 -c "from harness_engine.core import ExecutionController; print('OK')"
```

---

### Phase 2: Memory System（2-3周）

**目标**：实现记忆层的存储、读取、遗忘

**文件**：
- `memory/session_memory.py` - 会话记忆
- `memory/memory_system.py` - 主入口
- `memory/entity_resolver.py` - 实体消解
- `vector_store/qdrant.py` - Qdrant集成

**文件**（分布式支持）：
- `memory/domain_memory.py` - 领域记忆
- `memory/user_memory.py` - 用户记忆
- `memory/pattern_db.py` - 模式库
- `memory/forgetting.py` - 遗忘机制
- `memory/pattern_learner.py` - 模式学习

**验证**：
```python
# 实体消解测试
resolver = EntityResolver()
result = await resolver.resolve("张三提的那个工单", context)
assert result.resolved is not None
```

---

### Phase 3: Input Harness（1-2周）

**目标**：文本规范化和实体提取

**文件**：
- `input/text_normalizer.py`
- `input/entity_extractor.py`
- `input/input_validator.py`

**验证**：
```python
input_harness = InputHarness(config)
result = input_harness.process("帮我处理供应商A的付款审批")
assert result.operation_type == "approval.process"
```

---

### Phase 4: Execution Harness（2-3周）

**目标**：断点续跑、错误恢复、不可逆操作拦截

**文件**：
- `execution/checkpoint_manager.py` - Redis断点管理
- `execution/capability_evaluator.py` - 能力评估
- `execution/barrier_controller.py` - 屏障控制
- `execution/retry_policy.py` - 重试策略
- `execution/compensating_engine.py` - 补偿引擎

**验证**：
```python
# 断点续跑测试
engine = ExecutionHarness(redis_client)
# 模拟失败→恢复→继续执行
```

---

### Phase 5: Output Harness（1周）

**目标**：输出校验、敏感过滤、审计日志

**文件**：
- `output/result_validator.py`
- `output/sanitizer.py`
- `output/audit_logger.py`

**验证**：
```python
# 输出安全测试
sanitizer = Sanitizer()
result = sanitizer.sanitize(output, rules)
assert result.pii_detected == False
```

---

### Phase 6: Domain Bridge + Multi-Domain（2周）

**目标**：领域插件系统、多领域隔离

**文件**：
- `domain/base.py` - 领域插件基类
- `domain/capability_mapper.py` - 能力映射
- `domain/permission_resolver.py` - 权限解析
- `domain/domain_registry.py` - 领域注册表
- `examples/approval/` - 审批领域示例

**验证**：
```python
# 领域隔离测试
registry = DomainRegistry()
registry.register(Domain(id="auto", name="汽车", isolation_level="strict"))
assert registry.can_access("user1", "auto") == True
assert registry.can_access("user1", "medical") == False
```

---

### Phase 7: LLM集成 + 模式学习（2周）

**目标**：小模型消解、学习系统

**文件**：
- `llm/minimax.py` - Minimax API集成
- `memory/pattern_learner.py` - 模式学习

**验证**：
```python
# 小模型消解测试
llm = MinimaxLLM(api_key="xxx")
result = await llm.disambiguate("张三提的那个工单", context)
assert result is not None
```

---

## 验收标准

### 功能验收

| 模块 | 验收条件 |
|------|----------|
| Input Harness | 能从自然语言中提取结构化参数 |
| Memory System | 实体消解准确率 > 85% |
| Execution Harness | 断点续跑成功率 100% |
| Output Harness | 敏感信息泄漏 0 次 |
| Multi-Domain | 领域隔离 100% |

### 性能验收

| 指标 | 目标 |
|------|------|
| 实体消解延迟 | < 500ms（规则）/ < 2s（模型） |
| Checkpoint 写入 | < 50ms |
| 向量检索 | < 100ms |

---

## 技术依赖

```txt
# requirements.txt

# Core
pyyaml>=6.0
pydantic>=2.0

# Async
aiohttp>=3.8
asyncio

# Storage
redis>=5.0
qdrant-client>=1.0

# LLM (云端API可选)
requests

# Testing
pytest>=7.0
pytest-asyncio>=0.21
```

---

## 下一步

1. 确认计划
2. 开始 Phase 1: 核心骨架实现
3. 同步搭建开发环境（Redis、Qdrant）

---

## 变更记录

| 日期 | 版本 | 变更说明 |
|------|------|----------|
| 2026-05-08 | v0.1 | 初始版本 |
