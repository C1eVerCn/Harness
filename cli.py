#!/usr/bin/env python3
"""Harness Legal - AI-powered contract analysis CLI.

Usage:
  python cli.py risks    <contract.pdf>    Identify risky clauses
  python cli.py summary  <contract.pdf>    Generate contract summary
  python cli.py analyze  <contract.pdf>    Full analysis (risks + summary)
  python cli.py compare  <a.pdf> <b.pdf>   Compare two contracts
  python cli.py clauses  <contract.pdf> <type1,type2,...>   Extract clauses

Environment:
  MINIMAX_API_KEY     MiniMax API key
  LLM_BASE_URL        API base URL (default: https://api.minimaxi.com/v1)
  LLM_MODEL           Model name (default: MiniMax-M2.7-highspeed)
  OLLAMA_HOST         Ollama host (default: http://localhost:11434/v1)
  OLLAMA_MODEL        Ollama model (default: qwen2.5:14b)
"""

import asyncio
import os
import re
import sys
import textwrap
from pathlib import Path

# Auto-load .env file from project root
from dotenv import load_dotenv
load_dotenv(Path(__file__).parent / ".env")

C = {
    "reset": "\033[0m", "bold": "\033[1m", "dim": "\033[2m",
    "red": "\033[91m", "green": "\033[92m", "yellow": "\033[93m",
    "blue": "\033[94m", "cyan": "\033[96m",
}

def fmt(c, t):
    return f"{C.get(c,'')}{t}{C['reset']}"

def hr(title=""):
    w = 64
    if title:
        side = (w - len(title) - 2) // 2
        print(f"\n{fmt('bold', chr(9472) * side + ' ' + title + ' ' + chr(9472) * side)}")

def status(t):
    print(f"  {fmt('blue', chr(9679))} {t}")

def done(t):
    print(f"  {fmt('green', chr(10003))} {t}")

def warn(t):
    print(f"  {fmt('yellow', '!')} {t}")

def err(t):
    print(f"  {fmt('red', chr(10007))} {t}")


# ----- Engine setup -----

def create_gateway():
    from harness_engine.llm import LLMClient, LLMConfig, LLMGateway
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
        status(f"Local Ollama: {fmt('cyan', model)} at {host}")
        cfg = LLMConfig.ollama(model)
        cfg.base_url = host
        client = LLMClient(cfg)
        return LLMGateway(client=client)

    status(f"Cloud LLM: {fmt('cyan', model)}")
    client = LLMClient(LLMConfig.openai_compatible(base_url, api_key, model))
    return LLMGateway(client=client)


def create_legal_domain(gateway):
    from harness_engine.domain.legal_domain import LegalDomain
    domain = LegalDomain()
    domain.set_llm_gateway(gateway)
    return domain


# ----- PDF reader -----

def read_contract(path):
    fp = Path(path)
    if not fp.exists():
        err(f"File not found: {path}")
        sys.exit(1)

    if fp.suffix.lower() == ".pdf":
        status(f"Parsing PDF: {fp.name}")
        from harness_engine.input.pdf_parser import PDFParser
        parser = PDFParser()
        result = parser.extract_pages(str(fp))
        if result.is_scanned:
            warn("PDF appears to be scanned (very little text). OCR not supported.")
        text = result.full_text
        if not text.strip():
            err("No text extracted from PDF.")
            sys.exit(1)
        done(f"Extracted {len(text):,} chars from {result.page_count} pages")
        return text
    else:
        status(f"Reading: {fp.name}")
        text = fp.read_text(encoding="utf-8")
        done(f"Read {len(text):,} chars")
        return text


# ----- Output rendering -----

def _strip_think(text):
    """Remove <think>...</think> tags from MiniMax reasoning output."""
    return re.sub(r'<think>.*?</think>', '', text, flags=re.DOTALL).strip()

def render_risks(output):
    hr("RISK ANALYSIS")
    for line in output.split("\n"):
        s = line.strip()
        if not s: continue
        lo = s.lower()
        if any(w in lo for w in ("high", "severe", "严重", "高风险", "high")):
            print(fmt("red", f"  {s}"))
        elif any(w in lo for w in ("medium", "中等", "中风险")):
            print(fmt("yellow", f"  {s}"))
        elif any(w in lo for w in ("low", "轻微", "低风险")):
            print(fmt("green", f"  {s}"))
        else:
            print(f"  {s}")

def render_summary(output):
    hr("CONTRACT SUMMARY")
    print(textwrap.indent(output, "  "))

def render_clauses(output):
    hr("CLAUSE EXTRACTION")
    print(textwrap.indent(output, "  "))

def render_comparison(output):
    hr("CONTRACT COMPARISON")
    for line in output.split("\n"):
        s = line.strip()
        if not s: continue
        lo = s.lower()
        if any(w in lo for w in ("added", "新增", "增加")):
            print(fmt("green", f"  + {s}"))
        elif any(w in lo for w in ("removed", "删除", "移除")):
            print(fmt("red", f"  - {s}"))
        elif any(w in lo for w in ("modified", "修改", "变更", "changed")):
            print(fmt("yellow", f"  ~ {s}"))
        else:
            print(f"    {s}")

def render_result(output):
    clean = _strip_think(output)
    print(clean)


# ----- Desensitization -----

def desensitize(text):
    from harness_engine.input.input_harness import InputDesensitizer
    d = InputDesensitizer()
    safe = d.desensitize(text)
    if safe != text:
        done("Input desensitized (company names, IDs, phones replaced)")
    return safe, d


# ----- Commands -----

async def cmd_risks(domain, path):
    text = read_contract(path)
    safe, _ = desensitize(text)
    from harness_engine.core.interfaces import CapabilityInvocation
    inv = CapabilityInvocation(
        capability_id="legal.identify_risks",
        parameters={"contract_text": safe},
    )
    status("Analyzing contract for risks...")
    result = await domain.execute_capability(inv)
    done("Risk analysis complete")
    render_result(result["raw_output"])

async def cmd_summary(domain, path):
    text = read_contract(path)
    safe, _ = desensitize(text)
    from harness_engine.core.interfaces import CapabilityInvocation
    inv = CapabilityInvocation(
        capability_id="legal.summarize",
        parameters={"contract_text": safe},
    )
    status("Generating contract summary...")
    result = await domain.execute_capability(inv)
    done("Summary complete")
    render_result(result["raw_output"])

async def cmd_analyze(domain, path):
    text = read_contract(path)
    safe, desens = desensitize(text)
    from harness_engine.core.interfaces import CapabilityInvocation

    status("Step 1/2: Identifying risks...")
    inv1 = CapabilityInvocation(
        capability_id="legal.identify_risks",
        parameters={"contract_text": safe},
    )
    r1 = await domain.execute_capability(inv1)
    done("Risk analysis complete")

    status("Step 2/2: Generating summary...")
    inv2 = CapabilityInvocation(
        capability_id="legal.summarize",
        parameters={"contract_text": safe},
    )
    r2 = await domain.execute_capability(inv2)
    done("Summary complete")

    render_result(r1["raw_output"])
    render_result(r2["raw_output"])

    hr("DESENSITIZATION MAP")
    for placeholder, original in sorted(desens.reverse_mapping.items()):
        print(f"  {fmt('yellow', placeholder)} = {original}")

async def cmd_compare(domain, path_a, path_b):
    text_a = read_contract(path_a)
    text_b = read_contract(path_b)
    safe_a, _ = desensitize(text_a)
    safe_b, _ = desensitize(text_b)
    from harness_engine.core.interfaces import CapabilityInvocation
    inv = CapabilityInvocation(
        capability_id="legal.compare",
        parameters={"contract_a": safe_a, "contract_b": safe_b},
    )
    status(f"Comparing: {Path(path_a).name} vs {Path(path_b).name}")
    result = await domain.execute_capability(inv)
    done("Comparison complete")
    render_result(result["raw_output"])

async def cmd_clauses(domain, path, clause_types_str):
    text = read_contract(path)
    safe, _ = desensitize(text)
    clause_types = [c.strip() for c in clause_types_str.split(",")]
    from harness_engine.core.interfaces import CapabilityInvocation
    inv = CapabilityInvocation(
        capability_id="legal.extract_clauses",
        parameters={"contract_text": safe, "clause_types": clause_types},
    )
    status(f"Extracting clauses: {', '.join(clause_types)}")
    result = await domain.execute_capability(inv)
    done("Clause extraction complete")
    render_result(result["raw_output"])


# ----- Main -----

HELP_MSG = f"""Harness Legal {fmt('dim', '-- AI-powered contract analysis')}

{fmt('bold', 'Usage:')}
  python cli.py {fmt('cyan', 'risks')}    <contract.pdf>              Identify risky clauses
  python cli.py {fmt('cyan', 'summary')}  <contract.pdf>              Generate contract summary
  python cli.py {fmt('cyan', 'analyze')}  <contract.pdf>              Full analysis (risks + summary)
  python cli.py {fmt('cyan', 'compare')}  <a.pdf> <b.pdf>             Compare two contracts
  python cli.py {fmt('cyan', 'clauses')}  <contract.pdf> <types>      Extract specific clauses

{fmt('bold', 'Examples:')}
  python cli.py analyze contract.pdf
  python cli.py compare v1.pdf v2.pdf
  python cli.py clauses contract.pdf "breach,payment,ip"

{fmt('bold', 'Environment:')}
  MINIMAX_API_KEY     MiniMax API key
  LLM_BASE_URL        API base URL (default: https://api.minimaxi.com/v1)
  LLM_MODEL           Model (default: MiniMax-M2.7-highspeed)
  OLLAMA_HOST         Ollama host (default: http://localhost:11434/v1)
  OLLAMA_MODEL        Ollama model (default: qwen2.5:14b)
"""


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help", "help"):
        print(HELP_MSG)
        return

    command = sys.argv[1]

    try:
        gateway = create_gateway()
        domain = create_legal_domain(gateway)
    except Exception as e:
        err(f"Failed to initialize: {e}")
        sys.exit(1)

    try:
        if command == "risks" and len(sys.argv) >= 3:
            asyncio.run(cmd_risks(domain, sys.argv[2]))
        elif command == "summary" and len(sys.argv) >= 3:
            asyncio.run(cmd_summary(domain, sys.argv[2]))
        elif command == "analyze" and len(sys.argv) >= 3:
            asyncio.run(cmd_analyze(domain, sys.argv[2]))
        elif command == "compare" and len(sys.argv) >= 4:
            asyncio.run(cmd_compare(domain, sys.argv[2], sys.argv[3]))
        elif command == "clauses" and len(sys.argv) >= 4:
            asyncio.run(cmd_clauses(domain, sys.argv[2], sys.argv[3]))
        else:
            print(f"Unknown command or missing arguments: {command}")
            print(HELP_MSG)
            sys.exit(1)
    except KeyboardInterrupt:
        print(f"\n{fmt('yellow', 'Interrupted.')}")
        sys.exit(130)
    except Exception as e:
        err(f"Error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
