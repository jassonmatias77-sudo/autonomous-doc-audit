"""Ferramentas customizadas do agente autônomo (RAG + SQL), cientes de tenant."""
import json

from app.db import repository
from app.rag import vector_store


async def search_compliance_kb(query: str, tenant: str, top_k: int = 6) -> str:
    """Busca semântica na base interna de políticas de compliance do tenant.

    Use para encontrar regras, cláusulas padrão e limites de risco do
    documento em auditoria. Args: query (string, PT-BR), tenant (string),
    top_k (int). Returns: JSON string com regras e trechos relevantes.
    """
    hits = vector_store.search(query, top_k=top_k, tenant=tenant)
    return json.dumps(hits, ensure_ascii=False)


async def get_compliance_rules(rule_code: str, tenant: str) -> str:
    """Detalhes formais de uma regra de compliance pelo código (ex.: 'CMP-003').

    Args: rule_code (string), tenant (string). Returns: JSON string com
    título, severidade, categoria e descrição oficial da política.
    """
    rows = await repository.get_rules_by_code(rule_code, tenant)
    return json.dumps(rows, ensure_ascii=False)


async def get_document_metadata(document_id: str) -> str:
    """Status e metadados de um documento no pipeline de auditoria.

    Args: document_id (string, UUID). Returns: JSON string.
    """
    doc = await repository.get_document(document_id)
    return json.dumps(doc, ensure_ascii=False, default=str)
