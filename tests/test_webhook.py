from app.notifications.webhook import send_webhook, sign_body, verify_signature


def test_assinatura_hmac_roundtrip():
    body = b'{"document_id":"abc"}'
    sig = sign_body(body, "segredo")
    assert verify_signature(body, "segredo", sig)


def test_corpo_adulterado_e_rejeitado():
    body = b'{"document_id":"abc"}'
    sig = sign_body(body, "segredo")
    assert not verify_signature(b'{"document_id":"xyz"}', "segredo", sig)


def test_webhook_desabilitado_retorna_false():
    # AUDIT_WEBHOOK_URL vazio no default => entrega desligada, sem exceção
    assert send_webhook({"document_id": "abc"}) is False
