"""TTL dos chunks indexados no Qdrant (documentos sensíveis não ficam eternos)."""
import time


def ttl_expires_ts(days: int) -> int | None:
    """Unix ts de expiração; None = nunca expira (days <= 0)."""
    if days <= 0:
        return None
    return int(time.time() + days * 86400)
