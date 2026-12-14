"""Agente autônomo de auditoria com Agno: tool calling + structured outputs."""
import logging
import inspect
from typing import Literal

from agno.agent import Agent
from agno.models.google import Gemini
from agno.models.openai import OpenAIChat
from pydantic import BaseModel, Field

from app.agents.tools import get_compliance_rules, get_document_metadata, search_compliance_kb
from app.config import get_settings
from app.llm.prompts import AUDIT_SYSTEM_PROMPT, build_audit_user_prompt

log = logging.getLogger("audit.agent")


class Finding(BaseModel):
    clause: str = Field(..., description="Trecho citado do documento (entre aspas)")
    rule_code: str = Field(..., description="Código da política violada/verificada")
    severity: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
    rationale: str
    recommended_action: str


class AuditReportSchema(BaseModel):
    risk_level: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
    urgency: Literal["normal", "high", "critical"]
    summary: str = Field(..., description="Resumo executivo em PT-BR, 2-3 frases")
    findings: list[Finding]
    recommendations: list[str]


def _model_params(cls) -> set[str]:
    return set(inspect.signature(cls.__init__).parameters)


def _build_model():
    s = get_settings()
    if s.llm_provider == "openai":
        kwargs = {"id": s.llm_model, "api_key": s.openai_api_key}
        if s.llm_base_url:
            kwargs["base_url"] = s.llm_base_url
        # OpenAI-compatíveis (ex.: Ollama) rejeitam response_format + tools:
        # desliga a saída estruturada nativa e o Agno extrai JSON do texto.
        params = _model_params(OpenAIChat)
        if "supports_native_structured_outputs" in params:
            kwargs["supports_native_structured_outputs"] = False
        return OpenAIChat(**kwargs)
    return Gemini(id=s.llm_model, api_key=s.gemini_api_key)


def _agent_params() -> set[str]:
    """Parâmetros reais do Agent.__init__ na versão instalada do Agno."""
    return set(inspect.signature(Agent.__init__).parameters)


def structured_kwargs(schema: type[BaseModel]) -> dict:
    """Passa o schema ao Agno (`output_schema` na 3.x/7.x, `response_model` antes).

    Agno injeta `response_format`/json_schema quando o schema é definido. Em
    provedores OpenAI-compatíveis (ex.: Ollama) a *saída estruturada nativa*
    conflita com `tools`; esse conflito é resolvido em `_build_model` ao
    desligar `supports_native_structured_outputs`. Antes isto devolvia `{}` para
    esses provedores e o schema era perdido; o Agno 3.3 exige `output_schema`
    para produzir `resp.content` como objeto validado.
    """
    params = _agent_params()
    if "output_schema" in params:
        return {"output_schema": schema}
    if "response_model" in params:
        return {"response_model": schema}
    return {}


def parse_structured(content, schema: type[BaseModel]) -> dict | None:
    """Converte a saída do agente (modelo, dict ou JSON em texto) em dict validado."""
    import json

    if isinstance(content, schema):
        return content.model_dump()
    if isinstance(content, dict):
        return content
    if isinstance(content, str):
        start, end = content.find("{"), content.rfind("}")
        if 0 <= start < end:
            try:
                return schema.model_validate(json.loads(content[start:end + 1])).model_dump()
            except Exception:  # noqa: BLE001 — texto não é JSON de schema
                return None
    return None


def _ui_kwargs() -> dict:
    """Parâmetros de UI que existem na versão instalada do Agno."""
    params = _agent_params()
    kwargs = {}
    if "show_tool_calls" in params:
        kwargs["show_tool_calls"] = True
    if "markdown" in params:
        kwargs["markdown"] = False
    return kwargs


def build_audit_agent() -> Agent:
    """Agente com guardrails: CoT, ferramentas RAG/SQL, saída estruturada."""
    return Agent(
        name="Compliance Auditor",
        role="Auditar cláusulas de risco de documentos contra políticas internas",
        model=_build_model(),
        tools=[search_compliance_kb, get_compliance_rules, get_document_metadata],
        instructions=[AUDIT_SYSTEM_PROMPT],
        **structured_kwargs(AuditReportSchema),
        **_ui_kwargs(),
    )


async def run_audit(document_id: str, triage: dict, full_text: str,
                    tenant: str = "default") -> dict:
    agent = build_audit_agent()
    prompt = build_audit_user_prompt(document_id, triage, full_text, tenant)
    resp = await agent.arun(prompt)
    report = parse_structured(resp.content, AuditReportSchema)
    if report is None:
        raise ValueError(f"Saída do agente fora do schema esperado: {type(resp.content)}")
    return report
