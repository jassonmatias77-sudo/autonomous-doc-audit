"""API REST assíncrona: upload, consulta de relatórios, saúde. Multi-tenant + API keys."""
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile

from app.api.auth import current_caller, enforce_tenant
from app.api.schemas import ReportResponse, UploadResponse
from app.aws.clients import publish_event, s3_client, send_to_queue
from app.config import get_settings
from app.db import repository

router = APIRouter(prefix="/api/v1", tags=["audit"])

ALLOWED_TYPES = {"application/pdf", "image/jpeg", "image/png"}
MAX_BYTES = 20 * 1024 * 1024  # 20 MB


@router.post("/documents", response_model=UploadResponse, status_code=202)
async def upload_document(file: UploadFile = File(...), doc_type: str = Form("contract"),
                          tenant: str | None = Form(None),
                          caller: dict = Depends(current_caller)):
    """Recebe PDF, publica no S3 e emite evento -> Lambda -> SQS."""
    s = get_settings()
    if file.content_type not in ALLOWED_TYPES:
        raise HTTPException(415, f"tipo não suportado: {file.content_type}")
    raw = await file.read()
    if len(raw) > MAX_BYTES:
        raise HTTPException(413, "arquivo excede 20 MB")

    if caller.get("is_admin"):
        tenant = tenant or s.default_tenant
    else:
        if tenant and tenant != caller["tenant"]:
            raise HTTPException(403, "tenant não pertence a esta API key")
        tenant = caller["tenant"]

    doc_id = uuid.uuid4().hex[:12]
    key = f"{doc_id}/{file.filename}"
    s3_client().put_object(Bucket=s.s3_bucket, Key=key, Body=raw,
                           ContentType=file.content_type or "application/pdf")

    payload = {"document_id": doc_id, "key": key, "filename": file.filename,
               "doc_type": doc_type, "tenant": tenant}
    publish_event(payload)
    send_to_queue(payload)
    await repository.insert_document(doc_id, file.filename, doc_type,
                                     status="QUEUED", tenant=tenant)
    return UploadResponse(document_id=doc_id, tenant=tenant, status="QUEUED")


@router.get("/documents/{doc_id}/report", response_model=ReportResponse)
async def get_report(doc_id: str, caller: dict = Depends(current_caller)):
    """Endpoint de consulta do resultado da auditoria (isolado por tenant)."""
    report = await repository.get_report(doc_id)
    if not report:
        doc = await repository.get_document(doc_id)
        status = doc["status"] if doc else "NOT_FOUND"
        raise HTTPException(404, f"relatório indisponível (status={status})")
    enforce_tenant(caller, None, report.get("tenant"))
    return ReportResponse(document_id=doc_id, **report)


@router.get("/documents", response_model=list[ReportResponse])
async def list_reports(limit: int = Query(20, le=100), offset: int = Query(0, ge=0),
                       tenant: str | None = Query(None),
                       caller: dict = Depends(current_caller)):
    effective = enforce_tenant(caller, tenant)
    rows = await repository.list_reports(limit, offset, effective)
    return [ReportResponse(document_id=r["doc_id"], **r) for r in rows]


@router.get("/health")
async def health():
    return {"status": "ok", "service": "autonomous-doc-audit"}
