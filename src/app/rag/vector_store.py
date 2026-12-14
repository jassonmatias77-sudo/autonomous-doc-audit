"""Camada de acesso ao Qdrant (banco vetorial) com isolamento por tenant e TTL."""
import time
import uuid

from qdrant_client import QdrantClient
from qdrant_client.models import (Distance, FieldCondition, Filter, MatchValue, PointIdsList,
                                   PointStruct, Range, VectorParams)

from app.config import get_settings
from app.ocr.chunking import Chunk
from app.rag.embeddings import embed
from app.rag.ttl import ttl_expires_ts

_client: QdrantClient | None = None


def get_client() -> QdrantClient:
    global _client
    if _client is None:
        s = get_settings()
        if s.qdrant_local_path:
            # Modo embedded (sem servidor): ideal para dev/capturas locais.
            _client = QdrantClient(path=s.qdrant_local_path)
        else:
            _client = QdrantClient(url=s.qdrant_url)
    return _client


def ensure_collection() -> None:
    s = get_settings()
    client = get_client()
    existing = {c.name for c in client.get_collections().collections}
    if s.qdrant_collection not in existing:
        client.create_collection(
            collection_name=s.qdrant_collection,
            vectors_config=VectorParams(size=s.embedding_dim, distance=Distance.COSINE),
        )


def build_filter(tenant: str | None = None, source_filter: str | None = None) -> Filter | None:
    """Filtro combinado tenant + tipo; multi-tenancy no payload do Qdrant."""
    must = []
    if tenant:
        must.append(FieldCondition(key="tenant", match=MatchValue(value=tenant)))
    if source_filter:
        must.append(FieldCondition(key="type", match=MatchValue(value=source_filter)))
    return Filter(must=must) if must else None


def upsert_chunks(chunks: list[Chunk], tenant: str = "default") -> int:
    s = get_settings()
    if not chunks:
        return 0
    vectors = embed([c.text for c in chunks])
    expires = ttl_expires_ts(s.chunk_ttl_days)
    points = [
        PointStruct(
            id=uuid.UUID(c.point_id),
            vector=vectors[i].tolist(),
            payload={
                "tenant": tenant,
                "doc_id": c.doc_id,
                "kind": c.kind,
                "section_hint": c.section_hint,
                "text": c.text,
                "expires_at": expires,
            },
        )
        for i, c in enumerate(chunks)
    ]
    get_client().upsert(collection_name=s.qdrant_collection, points=points, wait=True)
    return len(points)


def add_policy_rules(rules: list[dict]) -> int:
    """Indexa as políticas internas de compliance por tenant."""
    s = get_settings()
    ensure_collection()
    texts = [f"{r['title']}: {r['description']}" for r in rules]
    vectors = embed(texts)
    points = [
        PointStruct(
            id=uuid.uuid5(uuid.NAMESPACE_URL, f"{r.get('tenant', 'default')}:{r['rule_code']}"),
            vector=vectors[i].tolist(),
            payload={
                "type": "policy",
                "tenant": r.get("tenant", "default"),
                "rule_code": r["rule_code"],
                "severity": r["severity"],
                "category": r["category"],
                "text": texts[i],
            },
        )
        for i, r in enumerate(rules)
    ]
    get_client().upsert(collection_name=s.qdrant_collection, points=points, wait=True)
    return len(points)


def _search_points(vector: list[float], limit: int, tenant: str | None,
                   source_filter: str | None):
    """Busca vetorial compatível com qdrant-client antigo (search) e novo (query_points).

    `client.search()` foi removido no qdrant-client >=1.15; `query_points()`
    devolve a mesma informação em `.points`. `requirements.txt` fixa <1.15,
    mas rodar local com a versão nova não pode quebrar a ferramenta RAG do
    agente — por isso os dois caminhos existem aqui.
    """
    s = get_settings()
    client = get_client()
    flt = build_filter(tenant, source_filter)
    if hasattr(client, "search"):
        return list(client.search(
            collection_name=s.qdrant_collection, query_vector=vector,
            limit=limit, with_payload=True, query_filter=flt,
        ))
    return list(client.query_points(
        collection_name=s.qdrant_collection, query=vector,
        limit=limit, with_payload=True, query_filter=flt,
    ).points)


def search(query: str, top_k: int = 6, tenant: str | None = None,
           source_filter: str | None = None) -> list[dict]:
    res = _search_points(embed([query])[0].tolist(), top_k, tenant, source_filter)
    return [
        {
            "score": round(p.score, 4),
            "tenant": p.payload.get("tenant"),
            "doc_id": p.payload.get("doc_id"),
            "kind": p.payload.get("kind"),
            "rule_code": p.payload.get("rule_code"),
            "severity": p.payload.get("severity"),
            "text": p.payload.get("text"),
        }
        for p in res
    ]


def delete_expired(tenant: str | None = None) -> int:
    """Remove chunks com expires_at no passado (scroll + delete por payload filter)."""
    now = int(time.time())
    must = [FieldCondition(key="expires_at", range=Range(lt=now))]
    if tenant:
        must.append(FieldCondition(key="tenant", match=MatchValue(value=tenant)))
    client = get_client()
    collection = get_settings().qdrant_collection
    ids: list = []
    offset = None
    while True:
        points, next_offset = client.scroll(
            collection_name=collection,
            scroll_filter=Filter(must=must),
            limit=256,
            offset=offset,
            with_payload=False,
        )
        ids.extend(p.id for p in points)
        if next_offset is None:
            break
        offset = next_offset
    if ids:
        # O cliente tem `delete(points_selector=...)`, não `delete_points`
        # (esse só existe na API REST interna). Usar o método público.
        client.delete(collection_name=collection,
                      points_selector=PointIdsList(points=ids), wait=True)
    return len(ids)
