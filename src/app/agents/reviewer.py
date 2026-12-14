"""Segundo agente (revisor adversarial) + validação determinística de evidência.

`consistency_check` é pura e testável sem LLM: descarta findings sem citação
textual e eleva o risco global à severidade máxima sobrevivente.
`review_report` usa um agente Agno separado que desafia cada finding.
"""
import json
import logging

from app.ml.risk_classifier import urgency_from_risk

log = logging.getLogger("audit.reviewer")

SEVERITY_ORDER = {"LOW": 0, "MEDIUM": 1, "HIGH": 2, "CRITICAL": 3}


def consistency_check(report: dict, triage: dict) -> dict:
    """Guardrail determinístico aplicado antes de persistir o relatório."""
    kept: list[dict] = []
    dropped = 0
    for f in report.get("findings", []):
        clause = f.get("clause", "")
        has_quote = any(q in clause for q in ('"', "“", "”", "«"))
        if not has_quote:
            dropped += 1
            continue
        if f.get("severity") not in SEVERITY_ORDER:
            dropped += 1
            continue
        kept.append(f)
    report["findings"] = kept

    risk = report.get("risk_level", "LOW")
    if kept:
        max_sev = max(kept, key=lambda f: SEVERITY_ORDER[f["severity"]])["severity"]
        if SEVERITY_ORDER.get(risk, 0) < SEVERITY_ORDER[max_sev]:
            risk = max_sev
    report["risk_level"] = risk
    report["urgency"] = urgency_from_risk(risk)
    report["review"] = {
        "kept_findings": len(kept),
        "dropped_findings": dropped,
        "triage_level": triage.get("risk_level"),
    }
    if dropped:
        log.info("reviewer: %d findings removidos por falta de evidência textual", dropped)
    return report


async def review_report(document_id: str, report: dict, full_text: str) -> dict:
    """Desafia o relatório com o agente adversarial (mesmo schema de saída)."""
    from agno.agent import Agent

    from app.agents.audit_agent import (AuditReportSchema, _build_model,
                                         parse_structured, structured_kwargs)
    from app.llm.prompts import REVIEW_SYSTEM_PROMPT, build_review_user_prompt

    agent = Agent(
        name="Adversarial Reviewer",
        role="Desafiar findings de auditoria antes da publicação",
        model=_build_model(),
        instructions=[REVIEW_SYSTEM_PROMPT],
        **structured_kwargs(AuditReportSchema),
    )
    resp = await agent.arun(build_review_user_prompt(document_id, report, full_text))
    reviewed = parse_structured(resp.content, AuditReportSchema)
    if reviewed is None:
        log.warning("reviewer: saída fora do schema; mantendo relatório do auditor")
        return report
    return reviewed


def as_json(report: dict) -> str:
    return json.dumps(report, ensure_ascii=False, default=str)
