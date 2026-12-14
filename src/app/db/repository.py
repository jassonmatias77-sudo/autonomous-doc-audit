"""Persistência em PostgreSQL (logs de auditoria, documentos, regras de compliance). Multi-tenant."""
import json
from contextlib import asynccontextmanager

from sqlalchemy import text as sql
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import get_settings

_engine = None
_session_factory = None


def get_engine():
    global _engine
    if _engine is None:
        _engine = create_async_engine(get_settings().database_url, pool_pre_ping=True)
    return _engine


def get_session_factory():
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(get_engine(), expire_on_commit=False)
    return _session_factory


@asynccontextmanager
async def session():
    async with get_session_factory()() as s:
        yield s


SCHEMA = [
    """CREATE TABLE IF NOT EXISTS documents (
        doc_id TEXT PRIMARY KEY,
        tenant TEXT NOT NULL DEFAULT 'default',
        filename TEXT NOT NULL,
        doc_type TEXT NOT NULL DEFAULT 'contract',
        triage_level TEXT,
        status TEXT NOT NULL DEFAULT 'QUEUED',
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        processed_at TIMESTAMPTZ
    )""",
    """CREATE TABLE IF NOT EXISTS compliance_rules (
        tenant TEXT NOT NULL DEFAULT 'default',
        rule_code TEXT NOT NULL,
        title TEXT NOT NULL,
        severity TEXT NOT NULL,
        category TEXT NOT NULL,
        description TEXT NOT NULL,
        source TEXT,
        PRIMARY KEY (tenant, rule_code)
    )""",
    """CREATE TABLE IF NOT EXISTS audit_reports (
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
    )""",
    "CREATE INDEX IF NOT EXISTS idx_reports_doc ON audit_reports(doc_id)",
    "CREATE INDEX IF NOT EXISTS idx_reports_tenant ON audit_reports(tenant)",
    "CREATE INDEX IF NOT EXISTS idx_documents_tenant ON documents(tenant)",
    """CREATE TABLE IF NOT EXISTS api_keys (
        key_hash TEXT PRIMARY KEY,
        tenant TEXT NOT NULL,
        is_admin BOOLEAN NOT NULL DEFAULT false,
        label TEXT,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )""",
    # Migração para bancos criados antes do multi-tenancy (devs com volume antigo).
    "ALTER TABLE documents ADD COLUMN IF NOT EXISTS tenant TEXT NOT NULL DEFAULT 'default'",
    "ALTER TABLE audit_reports ADD COLUMN IF NOT EXISTS tenant TEXT NOT NULL DEFAULT 'default'",
    "ALTER TABLE compliance_rules ADD COLUMN IF NOT EXISTS tenant TEXT NOT NULL DEFAULT 'default'",
]


async def ensure_schema() -> None:
    is_pg = get_engine().dialect.name.startswith("postgresql")
    stmts = SCHEMA if is_pg else SCHEMA_SQLITE
    async with session() as s:
        for stmt in stmts:
            await s.execute(sql(stmt))
        await s.commit()


# Variantes para SQLite (modo de captura local, sem servidor de banco).
SCHEMA_SQLITE = [
    """CREATE TABLE IF NOT EXISTS documents (
        doc_id TEXT PRIMARY KEY,
        tenant TEXT NOT NULL DEFAULT 'default',
        filename TEXT NOT NULL,
        doc_type TEXT NOT NULL DEFAULT 'contract',
        triage_level TEXT,
        status TEXT NOT NULL DEFAULT 'QUEUED',
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        processed_at TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS compliance_rules (
        tenant TEXT NOT NULL DEFAULT 'default',
        rule_code TEXT NOT NULL,
        title TEXT NOT NULL,
        severity TEXT NOT NULL,
        category TEXT NOT NULL,
        description TEXT NOT NULL,
        source TEXT,
        PRIMARY KEY (tenant, rule_code)
    )""",
    """CREATE TABLE IF NOT EXISTS audit_reports (
        report_id INTEGER PRIMARY KEY AUTOINCREMENT,
        tenant TEXT NOT NULL DEFAULT 'default',
        doc_id TEXT REFERENCES documents(doc_id) ON DELETE CASCADE,
        risk_level TEXT NOT NULL,
        urgency TEXT NOT NULL,
        summary TEXT,
        findings TEXT NOT NULL DEFAULT '[]',
        recommendations TEXT NOT NULL DEFAULT '[]',
        model_used TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    )""",
    "CREATE INDEX IF NOT EXISTS idx_reports_doc ON audit_reports(doc_id)",
    "CREATE INDEX IF NOT EXISTS idx_reports_tenant ON audit_reports(tenant)",
    "CREATE INDEX IF NOT EXISTS idx_documents_tenant ON documents(tenant)",
    """CREATE TABLE IF NOT EXISTS api_keys (
        key_hash TEXT PRIMARY KEY,
        tenant TEXT NOT NULL,
        is_admin BOOLEAN NOT NULL DEFAULT 0,
        label TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    )""",
]


async def insert_document(doc_id: str, filename: str, doc_type: str,
                          status: str = "QUEUED", tenant: str = "default") -> None:
    async with session() as s:
        await s.execute(
            sql("INSERT INTO documents (doc_id, tenant, filename, doc_type, status) "
                "VALUES (:doc_id, :tenant, :filename, :doc_type, :status) "
                "ON CONFLICT (doc_id) DO UPDATE SET status = EXCLUDED.status"),
            {"doc_id": doc_id, "tenant": tenant, "filename": filename,
             "doc_type": doc_type, "status": status},
        )
        await s.commit()


def _now_expr() -> str:
    """`now()` no PostgreSQL; CURRENT_TIMESTAMP no SQLite (modo local de captura)."""
    return "now()" if get_engine().dialect.name.startswith("postgresql") else "CURRENT_TIMESTAMP"


async def update_status(doc_id: str, status: str, triage_level: str | None = None,
                        processed: bool = False) -> None:
    async with session() as s:
        await s.execute(
            sql("UPDATE documents SET status = :status, "
                "triage_level = COALESCE(:triage, triage_level), "
                f"processed_at = CASE WHEN :processed THEN {_now_expr()} ELSE processed_at END "
                "WHERE doc_id = :doc_id"),
            {"doc_id": doc_id, "status": status, "triage": triage_level, "processed": processed},
        )
        await s.commit()


async def save_report(doc_id: str, report: dict, model_used: str,
                      tenant: str = "default") -> int:
    async with session() as s:
        # JSONB no PostgreSQL; JSON como texto no SQLite (modo local de captura).
        is_pg = get_engine().dialect.name == "postgresql+asyncpg"
        f_cast = "CAST(:findings AS JSONB)" if is_pg else ":findings"
        r_cast = "CAST(:recs AS JSONB)" if is_pg else ":recs"
        row = (await s.execute(
            sql("INSERT INTO audit_reports (tenant, doc_id, risk_level, urgency, summary, "
                "findings, recommendations, model_used) "
                f"VALUES (:doc_id_t, :doc_id, :risk, :urgency, :summary, {f_cast}, "
                f"{r_cast}, :model) RETURNING report_id"),
            {
                "doc_id_t": tenant,
                "doc_id": doc_id,
                "risk": report["risk_level"],
                "urgency": report["urgency"],
                "summary": report.get("summary", ""),
                "findings": json.dumps(report.get("findings", []), ensure_ascii=False),
                "recs": json.dumps(report.get("recommendations", []), ensure_ascii=False),
                "model": model_used,
            },
        )).fetchone()
        await s.commit()
        return int(row[0])


def _norm(d: dict) -> dict:
    """Normaliza colunas JSON (TEXT no SQLite) e timestamps para a API."""
    for k in ("findings", "recommendations"):
        if isinstance(d.get(k), str):
            d[k] = json.loads(d[k])
    ca = d.get("created_at")
    d["created_at"] = ca.isoformat() if hasattr(ca, "isoformat") else ca
    return d


async def get_report(doc_id: str) -> dict | None:
    async with session() as s:
        row = (await s.execute(
            sql("SELECT tenant, doc_id, risk_level, urgency, summary, findings, recommendations, "
                "model_used, created_at FROM audit_reports WHERE doc_id = :doc_id "
                "ORDER BY report_id DESC LIMIT 1"),
            {"doc_id": doc_id},
        )).fetchone()
    if not row:
        return None
    return _norm(dict(row._mapping))


async def list_reports(limit: int = 20, offset: int = 0,
                       tenant: str | None = None) -> list[dict]:
    async with session() as s:
        rows = (await s.execute(
            sql("SELECT tenant, doc_id, risk_level, urgency, summary, model_used, created_at "
                "FROM audit_reports WHERE (:tenant IS NULL OR tenant = :tenant) "
                "ORDER BY report_id DESC LIMIT :lim OFFSET :off"),
            {"lim": limit, "off": offset, "tenant": tenant},
        )).fetchall()
    return [_norm(dict(r._mapping)) for r in rows]


async def get_document(doc_id: str) -> dict | None:
    async with session() as s:
        row = (await s.execute(
            sql("SELECT tenant, doc_id, filename, doc_type, status, triage_level, created_at, "
                "processed_at FROM documents WHERE doc_id = :doc_id"),
            {"doc_id": doc_id},
        )).fetchone()
    return dict(row._mapping) if row else None


async def get_rules_by_code(rule_code: str, tenant: str = "default") -> list[dict]:
    async with session() as s:
        rows = (await s.execute(
            sql("SELECT tenant, rule_code, title, severity, category, description, source "
                "FROM compliance_rules WHERE rule_code = :code AND tenant = :tenant"),
            {"code": rule_code, "tenant": tenant},
        )).fetchall()
    return [dict(r._mapping) for r in rows]


async def seed_rules(rules: list[dict]) -> int:
    async with session() as s:
        for r in rules:
            await s.execute(
                sql("INSERT INTO compliance_rules (tenant, rule_code, title, severity, category, "
                    "description, source) "
                    "VALUES (:tenant, :code, :title, :sev, :cat, :desc, :src) "
                    "ON CONFLICT (tenant, rule_code) DO UPDATE SET description = EXCLUDED.description"),
                {"tenant": r.get("tenant", "default"), "code": r["rule_code"],
                 "title": r["title"], "sev": r["severity"], "cat": r["category"],
                 "desc": r["description"], "src": r.get("source", "internal")},
            )
        await s.commit()
    return len(rules)


async def get_training_samples(tenant: str | None = None,
                               limit: int = 500) -> list[tuple[str, str]]:
    """Histórico de findings (texto da cláusula + rationale, severidade) para retrain."""
    if not get_engine().dialect.name.startswith("postgresql"):
        return []  # jsonb_array_elements é exclusivo do PostgreSQL
    async with session() as s:
        rows = (await s.execute(
            sql("SELECT jsonb_array_elements(findings) AS f FROM audit_reports "
                "WHERE (:tenant IS NULL OR tenant = :tenant) "
                "ORDER BY report_id DESC LIMIT :lim"),
            {"tenant": tenant, "lim": limit},
        )).fetchall()
    out: list[tuple[str, str]] = []
    for r in rows:
        f = r._mapping["f"]
        if isinstance(f, str):
            f = json.loads(f)
        text = f.get("clause", "") + " " + f.get("rationale", "")
        sev = f.get("severity", "")
        if text.strip() and sev in ("LOW", "MEDIUM", "HIGH", "CRITICAL"):
            out.append((text, sev))
    return out


async def get_api_key(key_hash: str) -> dict | None:
    async with session() as s:
        row = (await s.execute(
            sql("SELECT key_hash, tenant, is_admin, label FROM api_keys WHERE key_hash = :h"),
            {"h": key_hash},
        )).fetchone()
    return dict(row._mapping) if row else None


async def insert_api_key(key_hash: str, tenant: str, is_admin: bool = False,
                         label: str | None = None) -> None:
    async with session() as s:
        await s.execute(
            sql("INSERT INTO api_keys (key_hash, tenant, is_admin, label) "
                "VALUES (:h, :tenant, :admin, :label) "
                "ON CONFLICT (key_hash) DO NOTHING"),
            {"h": key_hash, "tenant": tenant, "admin": is_admin, "label": label},
        )
        await s.commit()
