"""Captura real da pipeline local: moto server (S3/SQS/EventBridge), Qdrant embedded,
SQLite e LLM Ollama com tool-calling. Gera capture.log + capture_report.json.

Uso: python scripts/local_capture.py  (com Ollama rodando em 127.0.0.1:11434)
"""
import json
import os
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.append(os.path.join(ROOT, ".libs"))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "src"))

os.environ.update({
    "AUDIT_AWS_ENDPOINT_URL": "http://127.0.0.1:5000",
    "AUDIT_DATABASE_URL": "sqlite+aiosqlite:///./capture.db",
    "AUDIT_QDRANT_LOCAL_PATH": os.path.join(ROOT, "qdrant_local"),
    "AUDIT_LLM_PROVIDER": "openai",
    "AUDIT_OPENAI_API_KEY": "ollama",
    "AUDIT_LLM_BASE_URL": "http://127.0.0.1:11434/v1",
    "AUDIT_LLM_MODEL": "devstral-small-2-24b-otimizado:latest",
    "AUDIT_OCR_PROVIDER": "local",
    "AUDIT_DEFAULT_TENANT": "acme",
    "AUDIT_SQS_POLL_SECONDS": "10",
    # credenciais dummy para o moto server
    "AWS_ACCESS_KEY_ID": "test",
    "AWS_SECRET_ACCESS_KEY": "test",
    "AWS_DEFAULT_REGION": "us-east-1",
})

import logging

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
    handlers=[logging.FileHandler(os.path.join(ROOT, "capture.log"), mode="w",
                                  encoding="utf-8"),
              logging.StreamHandler()],
)
log = logging.getLogger("capture")

# 1) moto server (emula S3, SQS, EventBridge)
import moto.server as ms

def moto_run():
    ms.main(["-p", "5000"])

threading.Thread(target=moto_run, daemon=True).start()
time.sleep(3)

from app.aws.clients import eventbridge_client, s3_client, sqs_client

s3_client().create_bucket(Bucket="audit-documents")
sqs_client().create_queue(QueueName="audit-processing-queue")
eventbridge_client().create_event_bus(Name="audit-events")

# 2) bootstrap: schema SQLite + seed de políticas no Postgres-síntese e Qdrant
import asyncio

from app.db import repository
from app.rag import vector_store
from app.rag.policy_docs import POLICY_RULES

asyncio.run(repository.ensure_schema())
vector_store.ensure_collection()
asyncio.run(repository.seed_rules(POLICY_RULES))
vector_store.add_policy_rules(POLICY_RULES)

# 3) worker consumer da fila SQS
from app.workers.sqs_worker import main as worker_main

threading.Thread(target=worker_main, daemon=True).start()

# 4) API FastAPI
import uvicorn

from app.main import app

server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=8000, log_level="warning"))
threading.Thread(target=server.run, daemon=True).start()
time.sleep(4)

# 5) upload do PDF de demo pela API
import httpx

from scripts.make_sample_pdf import build

build(os.path.join(ROOT, "samples", "contrato_demo.pdf"))
with open(os.path.join(ROOT, "samples", "contrato_demo.pdf"), "rb") as fh:
    r = httpx.post("http://127.0.0.1:8000/api/v1/documents",
                   files={"file": ("contrato_demo.pdf", fh, "application/pdf")},
                   data={"doc_type": "contract", "tenant": "acme"}, timeout=60)
resp = r.json()
doc_id = resp["document_id"]
log.info("upload aceito: %s", resp)

# 6) poll do relatório
report = None
for _ in range(160):
    rr = httpx.get(f"http://127.0.0.1:8000/api/v1/documents/{doc_id}/report", timeout=15)
    if rr.status_code == 200:
        report = rr.json()
        break
    time.sleep(4)

with open(os.path.join(ROOT, "capture_report.json"), "w", encoding="utf-8") as fh:
    json.dump({"document_id": doc_id, "report": report}, fh, ensure_ascii=False, indent=2)

if report:
    print("CAPTURE DONE", doc_id, report["risk_level"], len(report.get("findings", [])))
else:
    print("CAPTURE TIMEOUT - ver capture.log")
# mantém API de pé por um tempo para capturas de Swagger
time.sleep(20)
