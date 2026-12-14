CREATE TABLE IF NOT EXISTS documents (
    doc_id TEXT PRIMARY KEY,
    tenant TEXT NOT NULL DEFAULT 'default',
    filename TEXT NOT NULL,
    doc_type TEXT NOT NULL DEFAULT 'contract',
    triage_level TEXT,
    status TEXT NOT NULL DEFAULT 'QUEUED',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    processed_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS compliance_rules (
    tenant TEXT NOT NULL DEFAULT 'default',
    rule_code TEXT NOT NULL,
    title TEXT NOT NULL,
    severity TEXT NOT NULL,
    category TEXT NOT NULL,
    description TEXT NOT NULL,
    source TEXT,
    PRIMARY KEY (tenant, rule_code)
);

CREATE TABLE IF NOT EXISTS audit_reports (
    report_id SERIAL PRIMARY KEY,
    tenant TEXT NOT NULL DEFAULT 'default',
    doc_id TEXT REFERENCES documents(doc_id) ON DELETE CASCADE,
    risk_level TEXT NOT NULL,
    urgency TEXT NOT NULL,
    summary TEXT,
    findings JSONB NOT NULL DEFAULT '[]',
    recommendations JSONB NOT NULL DEFAULT '[]',
    model_used TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_reports_doc ON audit_reports(doc_id);
CREATE INDEX IF NOT EXISTS idx_reports_tenant ON audit_reports(tenant);
CREATE INDEX IF NOT EXISTS idx_documents_tenant ON documents(tenant);
CREATE INDEX IF NOT EXISTS idx_documents_status ON documents(status);
