"""Worker: consome a fila SQS e roda OCR -> RAG -> triagem -> agente -> relatório.

Multi-tenant (payload carrega tenant), webhook assinado de conclusão e
instrumentação de cada passo com `timed` (OTel quando disponível).
"""
import asyncio
import json
import logging

from tenacity import retry, stop_after_attempt, wait_exponential

from app.aws.clients import get_queue_url, publish_event, sqs_client
from app.config import get_settings
from app.ml.risk_classifier import triage
from app.observability import timed

log = logging.getLogger("audit.worker")


def parse_message(body: str) -> dict:
    msg = json.loads(body)
    if "detail" in msg:  # envelope EventBridge
        detail = msg["detail"]
        return json.loads(detail) if isinstance(detail, str) else detail
    return msg


def _process_sync(doc_id: str, key: str, filename: str, tenant: str) -> dict:
    """Etapas síncronas: OCR, indexação, triagem, agente e revisor.

    Imports tardios: o worker não carrega LLM/Qdrant em testes e deploys leves.
    """
    from app.ocr.chunking import chunk_document
    from app.ocr.extractor import extract_document
    from app.rag import vector_store

    with timed("ocr", doc_id=doc_id, tenant=tenant):
        blocks = extract_document(doc_id, key)
    full_text = "\n\n".join(b.text for b in blocks)
    if not full_text.strip():
        raise ValueError(f"Documento {doc_id} sem texto extraível")

    with timed("index", doc_id=doc_id, tenant=tenant):
        chunks = chunk_document(doc_id, blocks)
        n = vector_store.upsert_chunks(chunks, tenant)
        purged = vector_store.delete_expired(tenant)
    log.info("doc=%s: %d chunks indexados, %d expirados removidos", doc_id, n, purged)

    t = triage(full_text[:4000])
    log.info("doc=%s triagem: %s", doc_id, t)

    from app.agents.audit_agent import run_audit
    from app.agents.reviewer import consistency_check, review_report

    with timed("agent", doc_id=doc_id, tenant=tenant):
        report = asyncio.run(run_audit(doc_id, t, full_text, tenant))
        # Agente revisor adversarial (opcional via AUDIT_ENABLE_REVIEWER)
        if get_settings().enable_reviewer:
            report = asyncio.run(review_report(doc_id, report, full_text))

    # Guardrail determinístico: evidência textual obrigatória + risco coerente
    report = consistency_check(report, t)
    return {"report": report, "triage": t}


@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=2, min=2, max=20))
def handle_record(rec: dict) -> None:
    doc_id = rec["document_id"]
    key = rec["key"]
    filename = rec.get("filename", key)
    tenant = rec.get("tenant", get_settings().default_tenant)
    log.info("processando doc=%s tenant=%s key=%s", doc_id, tenant, key)

    from app.db import repository

    asyncio.run(repository.update_status(doc_id, "PROCESSING"))

    result = _process_sync(doc_id, key, filename, tenant)
    report, triage_info = result["report"], result["triage"]

    model_used = f"{get_settings().llm_provider}:{get_settings().llm_model}"
    report_id = asyncio.run(repository.save_report(doc_id, report, model_used, tenant))
    asyncio.run(repository.update_status(doc_id, "DONE",
                                         triage_level=triage_info["risk_level"], processed=True))

    event = {"document_id": doc_id, "report_id": report_id, "tenant": tenant,
             "risk_level": report["risk_level"], "urgency": report["urgency"]}
    publish_event(event, source="audit-worker")

    # Webhook assinado: falha de entrega não derruba o pipeline (relatório já salvo).
    from app.notifications.webhook import send_webhook

    try:
        if send_webhook(event):
            log.info("webhook entregue para doc=%s", doc_id)
    except Exception:
        log.warning("webhook falhou para doc=%s (relatório permanece salvo)", doc_id,
                    exc_info=True)

    log.info("doc=%s concluído risk=%s report_id=%s", doc_id, report["risk_level"], report_id)


def main() -> None:
    logging.basicConfig(level=get_settings().log_level,
                        format="%(asctime)s %(levelname)s %(name)s %(message)s")
    s = get_settings()
    queue_url = get_queue_url()
    from app.rag import vector_store
    vector_store.ensure_collection()
    log.info("worker iniciado; fila=%s", queue_url)
    sqs = sqs_client()

    while True:
        resp = sqs.receive_message(
            QueueUrl=queue_url,
            MaxNumberOfMessages=s.sqs_max_messages,
            WaitTimeSeconds=s.sqs_poll_seconds,
            VisibilityTimeout=120,
            MessageAttributeNames=["All"],
        )
        for m in resp.get("Messages", []):
            try:
                handle_record(parse_message(m["Body"]))
                sqs.delete_message(QueueUrl=queue_url, ReceiptHandle=m["ReceiptHandle"])
            except Exception:  # não deleta: mensagem volta à fila para retry
                log.exception("falha processando mensagem; será reprocessada após timeout")


if __name__ == "__main__":
    main()
