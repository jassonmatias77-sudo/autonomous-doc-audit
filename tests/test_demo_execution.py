"""Testes do executor de demonstração (pipeline real, folhas determinísticas).

Provam, sem rede/LLM/Qdrant:
  - o contrato de demo tem 8 cláusulas e todas são detectadas (incl. a última);
  - OBJETO (sem regra relevante) não gera achado inventado;
  - as 7 cláusulas de risco casam com a política correta;
  - toda citação de finding existe verbatim no documento (guardrail de evidência);
  - o risco global é CRITICAL e a urgência coerente.
"""
import importlib.util
import io
from pathlib import Path

import pdfplumber
import pytest

ROOT = Path(__file__).resolve().parents[1]


def _rde():
    spec = importlib.util.spec_from_file_location("rde", ROOT / "scripts" / "run_demo_execution.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _texto_pdf() -> str:
    with open(ROOT / "samples" / "contrato_demo.pdf", "rb") as f:
        raw = f.read()
    with pdfplumber.open(io.BytesIO(raw)) as pdf:
        return "\n".join((p.extract_text() or "") for p in pdf.pages)


POLICY = [("CMP-00%d" % i, sev) for i, sev in [
    (1, "HIGH"), (2, "CRITICAL"), (3, "CRITICAL"), (4, "HIGH"),
    (5, "MEDIUM"), (6, "CRITICAL"), (7, "HIGH"), (8, "MEDIUM")]]


class _S:
    default_tenant = "acme"


def _run():
    rde = _rde()
    txt = _texto_pdf()
    tools = {"search_compliance_kb": lambda q, t, top_k=6:
             [{"rule_code": c, "severity": s, "text": ""} for c, s in POLICY]}
    prompt = "--- TEXTO EXTRAÍDO ---\n" + txt + "\n--- FIM ---\n tenant='acme'"
    return rde, txt, rde.DemoExecutor(tools, _S()).run(prompt)


@pytest.mark.regression
def test_detecta_as_oito_clausulas_inclusive_a_ultima():
    rde = _rde()
    cl = rde._extrair_clausulas(_texto_pdf())
    assert len(cl) == 8
    assert cl[-1]["numero"].startswith("CLÁUSULA 8")


@pytest.mark.regression
def test_objeto_nao_gera_achado_e_risco_critico():
    _, _, rep = _run()
    assert rep["risk_level"] == "CRITICAL"
    assert rep["urgency"] == "critical"
    assert len(rep["findings"]) == 7
    assert not any("OBJETO" in f["clause"] for f in rep["findings"])


@pytest.mark.regression
def test_cada_clausula_de_risco_casa_a_politica_certa():
    _, _, rep = _run()
    codes = [f["rule_code"] for f in rep["findings"]]
    assert codes == ["CMP-006", "CMP-001", "CMP-002", "CMP-003",
                     "CMP-007", "CMP-004", "CMP-008"]


@pytest.mark.regression
def test_toda_citacao_existe_verbatim_no_documento():
    rde, txt, rep = _run()
    doc = rde._norm(txt)
    for f in rep["findings"]:
        trecho = f["clause"].strip().strip('"“”«»')
        assert rde._norm(trecho) in doc, "citação inventada: %r" % trecho[:60]
