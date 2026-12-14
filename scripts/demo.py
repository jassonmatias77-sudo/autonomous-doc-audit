"""Demo de ponta a ponta: sobe a API local, envia o PDF, polla o relatório.

Uso (com docker compose up e worker rodando):
    python scripts/demo.py
"""
import time
from pathlib import Path

import httpx

BASE = "http://localhost:8000/api/v1"


def main() -> None:
    sample = Path("samples/contrato_demo.pdf")
    if not sample.exists():
        from scripts.make_sample_pdf import build
        build(str(sample))

    with sample.open("rb") as fh:
        resp = httpx.post(
            f"{BASE}/documents",
            files={"file": (sample.name, fh, "application/pdf")},
            data={"doc_type": "contract", "tenant": "default"},
            timeout=30,
        )
    resp.raise_for_status()
    doc_id = resp.json()["document_id"]
    print(f"documento {doc_id} enfileirado; aguardando o worker...")

    for _ in range(60):
        r = httpx.get(f"{BASE}/documents/{doc_id}/report", timeout=10)
        if r.status_code == 200:
            report = r.json()
            print("RISCO:", report["risk_level"], "URGÊNCIA:", report["urgency"])
            for f in report["findings"]:
                print(f"- [{f['severity']}] {f['rule_code']}: {f['rationale']}")
            return
        time.sleep(5)
    print("timeout: verifique os logs do worker (docker compose logs worker)")


if __name__ == "__main__":
    main()
