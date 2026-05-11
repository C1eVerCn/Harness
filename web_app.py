"""Harness Legal - FastAPI Web Application."""

import os
import uuid
import asyncio
from pathlib import Path
from datetime import datetime
from typing import Any

from dotenv import load_dotenv
load_dotenv(Path(__file__).parent / ".env")

from fastapi import FastAPI, UploadFile, HTTPException, BackgroundTasks
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from harness_engine.llm import LLMClient, LLMConfig, LLMGateway
from harness_engine.domain.legal_domain import LegalDomain
from harness_engine.input import PDFParser, InputDesensitizer


# ─── App Setup ───────────────────────────────────────────────────────────────

app = FastAPI(title="Harness Legal", version="1.0.0")

_engine: LegalDomain | None = None
_gateway: LLMGateway | None = None


def get_gateway() -> LLMGateway:
    global _gateway
    if _gateway is None:
        mk = os.getenv("MINIMAX_API_KEY")
        dk = os.getenv("DEEPSEEK_API_KEY")
        ck = os.getenv("CLAUDE_API_KEY") or os.getenv("ANTHROPIC_API_KEY")
        ok = os.getenv("OPENAI_API_KEY")
        api_key = mk or dk or ck or ok

        if mk:
            base_url = os.getenv("LLM_BASE_URL", "https://api.minimaxi.com/v1")
            model = os.getenv("LLM_MODEL", "MiniMax-M2.7-highspeed")
        elif api_key:
            base_url = os.getenv("LLM_BASE_URL", "https://api.deepseek.com/v1")
            model = os.getenv("LLM_MODEL", "deepseek-chat")
        else:
            model = os.getenv("OLLAMA_MODEL", "qwen2.5:14b")
            host = os.getenv("OLLAMA_HOST", "http://localhost:11434/v1")
            cfg = LLMConfig.ollama(model)
            cfg.base_url = host
            _gateway = LLMGateway(client=LLMClient(cfg))
            return _gateway

        _gateway = LLMGateway(client=LLMClient(LLMConfig.openai_compatible(base_url, api_key, model)))
    return _gateway


def get_legal_domain() -> LegalDomain:
    global _engine
    if _engine is None:
        _engine = LegalDomain()
        _engine.set_llm_gateway(get_gateway())
    return _engine


# ─── Request/Response Models ──────────────────────────────────────────────────

class AnalyzeRequest(BaseModel):
    text: str
    options: dict[str, bool] | None = None  # {risks: true, summary: true, clauses: true}


class UploadResponse(BaseModel):
    filename: str
    text: str
    pages: int
    is_scanned: bool
    char_count: int


class AnalysisResponse(BaseModel):
    plan_id: str
    risks: str
    summary: str
    clauses: str | None
    desensitization_map: dict[str, str]


# ─── Audit Logger ─────────────────────────────────────────────────────────────

AUDIT_DIR = Path("audit")
AUDIT_DIR.mkdir(exist_ok=True)


def audit_log(action: str, plan_id: str, user_id: str, details: dict[str, Any]):
    ts = datetime.now().isoformat()
    import json
    line = json.dumps({"ts": ts, "action": action, "plan_id": plan_id, "user_id": user_id, **details})
    day = datetime.now().strftime("%Y-%m-%d")
    audit_file = AUDIT_DIR / f"{day}.jsonl"
    with open(audit_file, "a") as f:
        f.write(line + "\n")


# ─── Helpers ─────────────────────────────────────────────────────────────────

import re

def _strip_think(text: str) -> str:
    """Remove <think>...</think> reasoning tags from MiniMax output."""
    return re.sub(r'<think>.*?</think>', '', text, flags=re.DOTALL).strip()


# ─── Analysis Pipeline ────────────────────────────────────────────────────────

async def run_analysis(text: str, options: dict[str, bool] | None = None) -> dict[str, str | None]:
    options = options or {"risks": True, "summary": True, "clauses": True}
    plan_id = str(uuid.uuid4())
    user_id = "web_user"

    domain = get_legal_domain()
    results: dict[str, str | None] = {"risks": None, "summary": None, "clauses": None}

    from harness_engine.core.interfaces import CapabilityInvocation

    if options.get("risks"):
        inv = CapabilityInvocation(
            capability_id="legal.identify_risks",
            parameters={"contract_text": text},
        )
        r = await domain.execute_capability(inv)
        results["risks"] = _strip_think(r.get("raw_output", ""))

    if options.get("summary"):
        inv = CapabilityInvocation(
            capability_id="legal.summarize",
            parameters={"contract_text": text},
        )
        r = await domain.execute_capability(inv)
        results["summary"] = _strip_think(r.get("raw_output", ""))

    if options.get("clauses"):
        inv = CapabilityInvocation(
            capability_id="legal.extract_clauses",
            parameters={
                "contract_text": text,
                "clause_types": ["违约条款", "付款条款", "保密条款", "知识产权", "争议解决", "合同解除", "自动续约", "责任限制"],
            },
        )
        r = await domain.execute_capability(inv)
        results["clauses"] = _strip_think(r.get("raw_output", ""))

    audit_log("analyze_complete", plan_id, user_id, {"options": options, "chars": len(text)})
    return results


# ─── API Endpoints ───────────────────────────────────────────────────────────

@app.get("/api/health")
def health():
    return {"status": "ok", "model": get_gateway().model if _gateway else "not set"}


@app.post("/api/upload", response_model=UploadResponse)
async def upload_file(file: UploadFile):
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in (".pdf", ".txt", ".text"):
        raise HTTPException(400, f"Unsupported file type: {suffix}")

    content = await file.read()

    if suffix == ".pdf":
        import tempfile, os
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".pdf")
        tmp.write(content)
        tmp.flush()
        tmp_path = tmp.name
        try:
            parser = PDFParser()
            result = parser.extract_pages(tmp_path)
            text = result.full_text
            is_scanned = result.is_scanned
            pages = result.page_count
        finally:
            os.unlink(tmp_path)
    else:
        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError:
            text = content.decode("gbk", errors="replace")
        is_scanned = False
        pages = 1

    if not text.strip():
        raise HTTPException(400, "No text could be extracted from the file")

    return UploadResponse(
        filename=file.filename or "untitled",
        text=text,
        pages=pages,
        is_scanned=is_scanned,
        char_count=len(text),
    )


@app.post("/api/analyze", response_model=AnalysisResponse)
async def analyze(req: AnalyzeRequest, background: BackgroundTasks):
    plan_id = str(uuid.uuid4())

    audit_log("analyze_start", plan_id, "web_user", {"chars": len(req.text)})

    desensitizer = InputDesensitizer()
    safe_text = desensitizer.desensitize(req.text)

    results = await run_analysis(safe_text, req.options)

    return AnalysisResponse(
        plan_id=plan_id,
        risks=results["risks"] or "",
        summary=results["summary"] or "",
        clauses=results["clauses"],
        desensitization_map=dict(desensitizer.reverse_mapping),
    )


# ─── Frontend ────────────────────────────────────────────────────────────────

STATIC_DIR = Path("web_app/static")
STATIC_DIR.mkdir(exist_ok=True)

if (STATIC_DIR / "favicon.svg").exists() is False:
    (STATIC_DIR / "favicon.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="8" fill="#1a2744"/><text x="16" y="22" font-size="18" text-anchor="middle" fill="#00d4aa" font-family="sans-serif" font-weight="bold">H</text></svg>'
    )

app.mount("/static", StaticFiles(directory="web_app/static"), name="static")

HTML_CONTENT = Path("web_app/templates/index.html").read_text()
app.add_route("/", lambda _: HTMLResponse(HTML_CONTENT), methods=["GET"])


# ─── Entry Point ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8080, reload=False)
