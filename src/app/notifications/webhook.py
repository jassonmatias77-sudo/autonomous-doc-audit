"""Webhook assinado de conclusão (HMAC-SHA256) entregue via httpx com retry."""
import hashlib
import hmac
import json

import httpx
from tenacity import retry, stop_after_attempt, wait_exponential

from app.config import get_settings

SIGNATURE_HEADER = "X-Audit-Signature"


def sign_body(body: bytes, secret: str) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def verify_signature(body: bytes, secret: str, signature: str) -> bool:
    """O receptor deve recomputar o HMAC do corpo bruto e comparar em tempo constante."""
    return hmac.compare_digest(sign_body(body, secret), signature)


@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=2, min=1, max=10), reraise=True)
def _post(url: str, body: bytes, signature: str) -> None:
    resp = httpx.post(
        url,
        content=body,
        headers={"Content-Type": "application/json", SIGNATURE_HEADER: signature},
        timeout=15,
    )
    resp.raise_for_status()


def send_webhook(payload: dict) -> bool:
    """Retorna False quando desabilitado (AUDIT_WEBHOOK_URL vazio); True após entrega."""
    s = get_settings()
    if not s.webhook_url:
        return False
    body = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
    _post(s.webhook_url, body, sign_body(body, s.webhook_secret))
    return True
