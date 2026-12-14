"""Schemas Pydantic da API (validação de entrada/saída)."""
from pydantic import BaseModel, Field


class DocumentResponse(BaseModel):
    document_id: str
    status: str
    filename: str
    doc_type: str
    triage_level: str | None = None
    created_at: str | None = None


class FindingSchema(BaseModel):
    clause: str
    rule_code: str
    severity: str
    rationale: str
    recommended_action: str


class ReportResponse(BaseModel):
    document_id: str
    tenant: str = "default"
    risk_level: str
    urgency: str
    summary: str | None = None
    findings: list[FindingSchema] = []
    recommendations: list[str] = []
    model_used: str | None = None
    created_at: str | None = None


class UploadResponse(BaseModel):
    document_id: str
    tenant: str = "default"
    status: str
    detail: str = Field(default="documento enfileirado para auditoria assíncrona")
