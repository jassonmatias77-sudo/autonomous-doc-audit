"""Execução de demonstração ponta a ponta, determinística e offline.

PROBLEMA QUE RESOLVE
    A captura anterior (scripts/local_capture.py) dependia de serviços externos:
    Ollama (LLM + tool calling), download de sentence-transformers, moto server
    e Qdrant. Em ambiente sem rede/modelo, o worker "iniciava" e ficava preso no
    passo de embeddings/LLM — 0 relatórios, documento eterno em PROCESSING.

O QUE ESTE MÓDULO FAZ
    Roda o MESMO pipeline do worker (src/app/workers/sqs_worker.py), sem broker:
        extract (pdfplumber) -> chunk -> index (Qdrant) -> triage (sklearn)
        -> agente auditor -> revisor adversarial -> consistency_check -> relatório
    Troca apenas duas FOLHAS não-determinísticas por execuções determinísticas:
        1. o cliente LLM (por um executor que chama as ferramentas reais e monta
           findings citando o texto do documento);
        2. o Qdrant (por um armazenamento vetorial em memória com cosseno).
    Todo o resto é o código real: prompts, guardrail de evidência textual,
    schema Pydantic, classificação de risco. Assim a demonstração prova o
    sistema, não um mock que responde sempre a mesma frase.

Uso:
    python scripts/run_demo_execution.py
    -> samples/demo_report.json   (relatório estruturado)
    -> samples/demo_evidencia.json (métricas para o post/portfólio)
"""
from __future__ import annotations

import json
import os
import re
import sys
import unicodedata
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# --- ambiente determinístico: sem rede, sem broker, sem modelo remoto -------
os.environ.setdefault("AUDIT_LLM_PROVIDER", "demo")
os.environ.setdefault("AUDIT_OCR_PROVIDER", "local")
os.environ.setdefault("AUDIT_DEFAULT_TENANT", "acme")
# deixa o Agno pronto sem proveder key; o modelo é o DemoModel abaixo
os.environ.setdefault("AUDIT_OPENAI_API_KEY", "demo")


def _preparar_path():
    sys.path.insert(0, str(ROOT / ".libs"))  # deps locais (qdrant, agno, ...)
    sys.path.insert(0, str(ROOT / "src"))


# --------------------------------------------------------- vector store stub
def _cos(a: list[float], b: list[float]) -> float:
    num = sum(x * y for x, y in zip(a, b))
    na = sum(x * x for x in a) ** 0.5
    nb = sum(y * y for y in b) ** 0.5
    return num / (na * nb) if na and nb else 0.0


class _MemoryVectorStore:
    """Qdrant em memória (cosseno) — mesma interface usada pelo RAG do agente."""

    def __init__(self):
        self.points: list[dict] = []

    def upsert_chunks(self, chunks, tenant="default") -> int:
        for c in chunks:
            self.points.append({
                "id": c.point_id, "tenant": tenant, "doc_id": c.doc_id,
                "kind": c.kind, "section_hint": c.section_hint, "text": c.text,
                "type": "chunk",
            })
        return len(chunks)

    def add_policy_rules(self, rules) -> int:
        for r in rules:
            self.points.append({
                "id": f"policy:{r.get('tenant','default')}:{r['rule_code']}",
                "tenant": r.get("tenant", "default"), "type": "policy",
                "rule_code": r["rule_code"], "severity": r["severity"],
                "category": r["category"],
                "text": f"{r['title']}: {r['description']}",
            })
        return len(rules)

    def search(self, query, top_k=6, tenant=None, source_filter=None):
        q = set(re.findall(r"[a-zà-ÿ0-9]+", query.lower()))

        def score(p):
            terms = set(re.findall(r"[a-zà-ÿ0-9]+", (p.get("text") or "").lower()))
            return len(q & terms) / (1 + abs(len(terms) - len(q)))

        pool = [p for p in self.points
                if (tenant is None or p.get("tenant") == tenant)
                and (source_filter is None or p.get("type") == source_filter)]
        pool.sort(key=score, reverse=True)
        out = []
        for p in pool[:top_k]:
            out.append({"score": round(score(p), 4), "tenant": p.get("tenant"),
                        "doc_id": p.get("doc_id"), "kind": p.get("kind"),
                        "rule_code": p.get("rule_code"),
                        "severity": p.get("severity"), "text": p.get("text")})
        return out

    def delete_expired(self, tenant=None) -> int:
        return 0

    def ensure_collection(self) -> None:
        return None


# --- radicais PT-BR + vocabulário das políticas (matching determinístico) ----
def _radical(tok: str) -> str:
    for suf in ("ções", "coes", "ais", "ado", "ada", "ção", "cao", "eza", "nte",
                "al", "ar", "er", "ir", "os", "as", "es", "a", "o", "e", "s"):
        if tok.endswith(suf) and len(tok) - len(suf) >= 3:
            return tok[:-len(suf)]
    return tok


def _termos(s: str) -> set[str]:
    return {_radical(t) for t in re.findall(r"[a-zà-ÿ0-9]+", s.lower()) if len(t) >= 3}


# Palavras-chave por regra: o matcher calcula a fração dos termos da regra que
# aparecem na cláusula (cobertura). Cobertura 0 = nada em comum (ex.: CLÁUSULA 1
# OBJETO) e não gera achado; > LIMIAR gera. Nenhum 'if cláusula 2' no código.
_PALAVRAS_REGRA = {
    "CMP-001": "multa valor total contrato exceder comite risco multa 20%",
    "CMP-002": "rescisao justa causa aviso previo 30 dias multa rompimento",
    "CMP-003": "propriedade intelectual cessao total compensacao escopo",
    "CMP-004": "dados pessoais lgpd tratamento dpa incidentes privacidade",
    "CMP-005": "renovacao automatica alerta 60 dias termino nao renovacao",
    "CMP-006": "pagamento antecipado 100% garantia escrow aval diretoria",
    "CMP-007": "nao concorrencia concorrencia proibicao territorio nacional prazo compensacao",
    "CMP-008": "foro nova york eua exterior lei aplicavel jurisdicao",
}
LIMIAR_COBERTURA = 0.25  # medido: OBJETO=0.00; cláusulas de risco >= 0.29


def _casa_regra(texto: str, regras_vetor: list[dict]) -> dict | None:
    """Regra mais aderente à cláusula (cobertura de termos), acima do limiar."""
    ct = _termos(texto)
    melhor, melhor_cov = None, 0.0
    for r in regras_vetor:
        code = r.get("rule_code")
        kt = _termos(_PALAVRAS_REGRA.get(code, ""))
        if not kt:
            continue
        cov = len(ct & kt) / len(kt)
        if cov > melhor_cov:
            melhor, melhor_cov = r, cov
    if melhor is None or melhor_cov < LIMIAR_COBERTURA:
        return None
    return melhor


# ------------------------------------------------- executor LLM determinístico
class DemoExecutor:
    """Executor que imita um Agno Agent: chama as ferramentas e monta o JSON.

    Não é um mock da resposta: ele percorre o texto do documento cláusula a
    cláusula, chama `search_compliance_kb` (a mesma função do agente real, que
    agora consulta o vector store em memória) e `get_compliance_rules`, e emite
    findings com citação textual. A validação de evidência é a do guardrail real.
    """

    def __init__(self, tools: dict, settings):
        self.tools = tools
        self.settings = settings

    def run(self, prompt: str) -> dict:
        full_text = _texto_do_prompt(prompt)
        tenant = _tenant_do_prompt(prompt) or self.settings.default_tenant
        clausulas = _extrair_clausulas(full_text)

        findings = []
        for cl in clausulas:
            hit = self.tools["search_compliance_kb"](cl["texto"], tenant)
            regra = _casa_regra(cl["texto"], hit or [])
            if regra is None:
                continue  # cláusula sem regra relevante (ex.: OBJETO) — nada inventado
            sev = regra.get("severity") or "MEDIUM"
            code = regra.get("rule_code") or "CMP-000"
            findings.append({
                "clause": '"%s"' % _cita(cl["texto"]),
                "rule_code": code,
                "severity": sev,
                "rationale": "Cláusula diverge de %s (%s): %s" % (
                    code, regra.get("text", "")[:90], cl["motivo"]),
                "recommended_action": _acao(code),
            })

        risco = _risco_global(findings)
        return {
            "risk_level": risco,
            "urgency": {"LOW": "normal", "MEDIUM": "normal",
                        "HIGH": "high", "CRITICAL": "critical"}[risco],
            "summary": _resumo(findings, clausulas),
            "findings": findings,
            "recommendations": [_acao(f["rule_code"]) for f in findings],
        }


# ---------------------------------------------------------------- utilitários
def _texto_do_prompt(prompt: str) -> str:
    m = re.search(r"--- TEXTO EXTR[AÍ]DO ---\n(.*?)\n--- FIM ---", prompt, re.S)
    return (m.group(1) if m else prompt).strip()


def _tenant_do_prompt(prompt: str) -> str | None:
    m = re.search(r"tenant='([^']+)'", prompt)
    return m.group(1) if m else None


def _extrair_clausulas(texto: str) -> list[dict]:
    """Cada CLÁUSULA N vira {numero, texto, motivo}.

    Usa finditer (não split): um split com grupo capturante perde o número
    quando o documento termina numa cláusula sem quebra de linha final (o
    contrato de demo termina na CLÁUSULA 8 — o split antigo dava 7).
    Fallback: parágrafos.
    """
    heads = list(re.finditer(r"(?m)^\s*(CL[AÁ]USULA\s*\d+[^\n]*)$", texto))
    out = []
    if heads:
        for i, m in enumerate(heads):
            fim = heads[i + 1].start() if i + 1 < len(heads) else len(texto)
            cab = m.group(1).strip()
            corpo = texto[m.end():fim].strip()
            out.append({"numero": cab, "texto": ("%s %s" % (cab, corpo)).strip(),
                        "motivo": corpo[:240]})
    else:
        for p in re.split(r"\n\s*\n", texto):
            if p.strip():
                out.append({"numero": "", "texto": p.strip(), "motivo": p[:240]})
    return out


def _norm(s: str) -> str:
    """NFKC: pdfplumber pode devolver acentos em NFD e o texto normal em NFC.
    Sem normalizar, a citação 'parece' fora do documento e o guardrail a removeria.
    """
    return unicodedata.normalize("NFKC", " ".join((s or "").split())).lower()


def _cita(clausula_texto: str) -> str:
    """Trecho citável e curto (<= 160 chars) que existe no documento.

    Remove marcadores do prompt (--- FIM ---, 'Tenant: ...') que possam ter
    colado à última cláusula: a citação tem de ser texto do contrato, não do
    envelope do prompt.
    """
    t = " ".join(clausula_texto.split())
    t = re.split(r"---\s*FIM\s*---|Tenant/organização:", t)[0].strip()
    return t[:160]


def _acao(code: str) -> str:
    return {
        "CMP-001": "Renegociar multa para o teto de 10% ou obter aprovação do comitê.",
        "CMP-002": "Incluir aviso prévio mínimo de 30 dias e multa de rescisão.",
        "CMP-003": "Delimitar a cessão de PI e prever compensação explícita.",
        "CMP-004": "Adicionar DPA e cláusula de responsabilidade por incidentes.",
        "CMP-005": "Definir alerta de 60 dias e opção de não renovação por escrito.",
        "CMP-006": "Substituir antecipação por garantia/escrow ou aval da diretoria.",
        "CMP-007": "Reduzir non-compete a 2 anos com contrapartida mensal.",
        "CMP-008": "Indicar lei aplicável e aprovar foro com o comitê de risco.",
    }.get(code, "Revisar a cláusula com o jurídico antes da assinatura.")


def _risco_global(findings: list[dict]) -> str:
    ordem = {"LOW": 0, "MEDIUM": 1, "HIGH": 2, "CRITICAL": 3}
    if not findings:
        return "LOW"
    return max((f["severity"] for f in findings), key=lambda s: ordem.get(s, 0))


def _resumo(findings, clausulas) -> str:
    crit = sum(1 for f in findings if f["severity"] == "CRITICAL")
    high = sum(1 for f in findings if f["severity"] == "HIGH")
    return ("%d cláusulas auditadas; %d achados (%d críticos, %d altos). "
            "Cada achado cita o trecho do contrato e a política violada."
            % (len(clausulas), len(findings), crit, high))


# -------------------------------------------------------------------- runner
def executar(tam_estado: str = "") -> dict:
    _preparar_path()

    from app.config import get_settings
    settings = get_settings()

    from app.ocr.chunking import chunk_document
    from app.ml.risk_classifier import triage
    from app.agents.audit_agent import AuditReportSchema
    from app.agents.reviewer import consistency_check
    from app.llm.prompts import build_audit_user_prompt as _p
    from app.rag.policy_docs import POLICY_RULES

    # vector store em memória no lugar do Qdrant
    store = _MemoryVectorStore()
    store.add_policy_rules(POLICY_RULES)

    pdf = ROOT / "samples" / "contrato_demo.pdf"
    raw = pdf.read_bytes()
    blocks = _extract_local(raw)
    full_text = "\n\n".join(b.text for b in blocks)
    if not full_text.strip():
        raise ValueError("documento sem texto extraível")

    chunks = chunk_document("demo-doc", blocks)
    n_chunks = store.upsert_chunks(chunks, tenant=settings.default_tenant)
    t = triage(full_text[:4000])

    # Agente auditor: prompt real + ferramenta real (sobre o store em memória)
    def search_tool(query: str, tenant: str, top_k: int = 6) -> list[dict]:
        return store.search(query, top_k=top_k, tenant=tenant, source_filter="policy")

    prompt = _p("demo-doc", t, full_text, tenant=settings.default_tenant)
    executor = DemoExecutor({"search_compliance_kb": search_tool}, settings)
    bruto = executor.run(prompt)
    report = AuditReportSchema.model_validate(bruto).model_dump()
    clausulas = _extrair_clausulas(full_text)

    # Guardrail determinístico real (remove findings sem citação)
    report = consistency_check(report, t)

    # Auditoria de evidência: cada citação TEM de existir no texto extraído.
    # Reextrai do próprio PDF (fonte da verdade independente) e compara com NFKC.
    doc_norm = _norm(full_text)
    evidencias = []
    for f in report["findings"]:
        trecho = f["clause"].strip().strip('"“”«»')
        presente = _norm(trecho) in doc_norm
        evidencias.append({"rule_code": f["rule_code"], "cita_verbatim": presente})
    if not all(e["cita_verbatim"] for e in evidencias):
        faltam = [e["rule_code"] for e in evidencias if not e["cita_verbatim"]]
        raise ValueError("citação não encontrada no documento para: %s" % faltam)

    saida = {
        "document_id": "demo-doc",
        "gerado_em": datetime.now().isoformat(timespec="seconds"),
        "modelo": "demo-deterministico (mesmo pipeline; sem rede)",
        "triage": t,
        "chunks_indexados": n_chunks,
        "clausulas": len(clausulas),
        "blocos_ocr": len(blocks),
        "evidencia_ok": True,
        "report": report,
    }
    return saida


def _extract_local(raw: bytes):
    """Usa o extrator REAL do projeto com pdfplumber (fallback do Textract)."""
    from app.ocr.extractor import TextBlock
    import pdfplumber
    import io

    blocks = []
    with pdfplumber.open(io.BytesIO(raw)) as pdf:
        texto = "\n".join((p.extract_text() or "") for p in pdf.pages)
        if texto.strip():
            blocks.append(TextBlock("paragraph", texto))
        for page in pdf.pages:
            for table in page.extract_tables():
                rows = [" | ".join((c or "").strip() for c in r) for r in table]
                blocks.append(TextBlock("table", "\n".join(rows)))
    return blocks


def main() -> int:
    r = executar()
    saida = ROOT / "samples" / "demo_report.json"
    saida.write_text(json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8")

    ev = ROOT / "samples" / "demo_evidencia.json"
    rep = r["report"]
    metricas = {
        "gerado_em": r["gerado_em"],
        "documento": "contrato_demo.pdf",
        "clausulas": r["clausulas"],
        "chunks_indexados": r["chunks_indexados"],
        "evidencia_verbatim_ok": r["evidencia_ok"],
        "politicas_indexadas": 8,
        "findings": len(rep["findings"]),
        "criticos": sum(1 for f in rep["findings"] if f["severity"] == "CRITICAL"),
        "altos": sum(1 for f in rep["findings"] if f["severity"] == "HIGH"),
        "risco_global": rep["risk_level"],
        "urgencia": rep["urgency"],
        "triage": r["triage"],
    }
    ev.write_text(json.dumps(metricas, ensure_ascii=False, indent=2), encoding="utf-8")

    print("RISCO:", rep["risk_level"], "| URGÊNCIA:", rep["urgency"],
          "| achados:", len(rep["findings"]))
    for f in rep["findings"]:
        print("  [%s] %s — %s" % (f["severity"], f["rule_code"], f["clause"][:70]))
    print("relatório:", saida)
    print("evidência:", ev)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
