"""Prompt rendering and raw code extraction (recording MSR and CSR without silent repair)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from jinja2 import Environment, FileSystemLoader

from generators.llm_client import generate_test_suite

_PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"
_CODE_BLOCK_RE = re.compile(r"```(?:python)?\s*\n(.*?)```", re.DOTALL)


@dataclass(frozen=True)
class ExtractedSuite:
    raw_text: str
    extracted_code: str
    msr: float
    csr: float
    total_tokens: int
    estimated_cost_usd: float
    generation_latency_ms: float = 0.0


def _sut_prompt_context(sut_name: str) -> str:
    if sut_name == "petclinic":
        return (
            "FastAPI PetClinic microservice (owners, pets with unique microchip & non-negative age_years, "
            "and visits validated against pet birth_date; faults PC01-PC04). "
            "Note: `client` fixture is pre-configured."
        )
    return (
        "FastAPI Order & Inventory microservice (JWT /auth/token, products, coupons, 10% tax, "
        "$15 shipping, BOLA tenant isolation, idempotency, concurrency TOCTOU, metamorphic filter/sort; faults F01-F16). "
        "Note: `client` and `auth_headers` fixtures are pre-configured."
    )


def render_prompt(strategy: str, openapi_summary: str, sut_name: str = "order_inventory") -> str:
    template_map = {
        "zero_shot": "zero_shot.j2",
        "few_shot": "few_shot.j2",
        "chain_of_code": "coc.j2",
        "combined": "combined.j2",
    }
    env = Environment(loader=FileSystemLoader(str(_PROMPTS_DIR)), autoescape=False)
    tmpl = env.get_template(template_map[strategy])
    return tmpl.render(
        openapi_summary=openapi_summary,
        sut_name=sut_name,
        sut_context=_sut_prompt_context(sut_name),
    )


def generate_and_extract(
    *,
    provider: str,
    model_id: str,
    strategy: str,
    openapi_summary: str,
    run_index: int = 0,
    temperature: float = 0.0,
    sut_name: str = "order_inventory",
) -> ExtractedSuite:
    prompt = render_prompt(strategy, openapi_summary, sut_name=sut_name)
    resp = generate_test_suite(
        provider=provider,
        model_id=model_id,
        strategy=strategy,
        prompt=prompt,
        run_index=run_index,
        temperature=temperature,
        sut_name=sut_name,
    )
    blocks = [b.strip() for b in _CODE_BLOCK_RE.findall(resp.raw_text) if b.strip()]
    msr = 1.0 if blocks else 0.0
    code = "\n\n".join(blocks) if blocks else resp.raw_text.strip()
    try:
        compile(code, "<extracted>", "exec")
        csr = 1.0 if code else 0.0
    except SyntaxError:
        csr = 0.0

    return ExtractedSuite(
        raw_text=resp.raw_text,
        extracted_code=code,
        msr=msr,
        csr=csr,
        total_tokens=resp.prompt_tokens + resp.completion_tokens,
        estimated_cost_usd=resp.estimated_cost_usd,
        generation_latency_ms=resp.generation_latency_ms,
    )
