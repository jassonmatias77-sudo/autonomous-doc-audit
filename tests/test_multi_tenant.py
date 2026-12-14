from app.llm.prompts import build_audit_user_prompt
from app.workers.sqs_worker import parse_message


def test_prompt_inclui_tenant_para_ferramentas():
    p = build_audit_user_prompt("doc1", {"risk_level": "HIGH", "score": 0.8},
                                "texto", tenant="acme")
    assert "tenant='acme'" in p


def test_tenant_default_quando_ausente():
    msg = parse_message('{"document_id":"a","key":"a/f.pdf"}')
    assert "tenant" not in msg  # worker aplica settings.default_tenant


def test_mensagem_preserva_tenant():
    msg = parse_message('{"document_id":"a","key":"a/f.pdf","tenant":"acme"}')
    assert msg["tenant"] == "acme"
