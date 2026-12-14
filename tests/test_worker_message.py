import json

from app.workers.sqs_worker import parse_message


def test_envelope_eventbridge_extradetalhe():
    inner = {"document_id": "abc", "key": "abc/f.pdf"}
    msg = {"detail": json.dumps(inner), "detail-type": "Object Created"}
    assert parse_message(json.dumps(msg)) == inner


def test_mensagem_direta_da_fila():
    body = json.dumps({"document_id": "abc", "key": "abc/f.pdf"})
    assert parse_message(body)["document_id"] == "abc"
