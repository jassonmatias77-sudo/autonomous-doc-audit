from datetime import datetime, timezone

from app.rag.ttl import ttl_expires_ts


def test_ttl_zero_nunca_expira():
    assert ttl_expires_ts(0) is None
    assert ttl_expires_ts(-1) is None


def test_ttl_dias_calcula_futuro():
    exp = ttl_expires_ts(90)
    assert exp > int(datetime.now(timezone.utc).timestamp())
    # 90 dias = 90*86400 s à frente (tolerância de execução)
    delta = exp - int(datetime.now(timezone.utc).timestamp())
    assert 90 * 86400 - 5 <= delta <= 90 * 86400 + 5
