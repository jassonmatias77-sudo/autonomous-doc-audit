"""Segurança de borda: API keys por tenant na FastAPI.

A key é entregue ao cliente uma única vez; o banco guarda apenas o hash SHA-256
(`scripts/create_api_key.py`). A dependência `current_caller` resolve o tenant do
chamador e `enforce_tenant` bloqueia acesso entre tenants.
"""
import hashlib

from fastapi import Header, HTTPException

from app.config import get_settings
from app.db import repository


def hash_key(plain: str) -> str:
    return hashlib.sha256(plain.encode("utf-8")).hexdigest()


async def current_caller(x_api_key: str | None = Header(None, alias="X-API-Key")) -> dict:
    """Resolves caller from X-API-Key. With AUDIT_REQUIRE_API_KEY off, allows all."""
    s = get_settings()
    if not s.require_api_key:
        return {"tenant": s.default_tenant, "is_admin": True}
    if not x_api_key:
        raise HTTPException(401, "header X-API-Key ausente")
    row = await repository.get_api_key(hash_key(x_api_key))
    if not row:
        raise HTTPException(403, "API key inválida")
    return row


def enforce_tenant(caller: dict, requested: str | None,
                   resource_tenant: str | None = None) -> str:
    """Tenant efetivo da chamada; 403 em acesso cross-tenant.

    - admins (key global) podem solicitar qualquer tenant;
    - tenants só enxergam o próprio;
    - `resource_tenant` é o dono do recurso acessado (relatório/documento).
    """
    if caller.get("is_admin"):
        return requested or caller.get("tenant")
    if requested and requested != caller["tenant"]:
        raise HTTPException(403, "tenant não pertence a esta API key")
    if resource_tenant is not None and resource_tenant != caller["tenant"]:
        raise HTTPException(403, "documento pertence a outro tenant")
    return caller["tenant"]
