"""Verificação leve e determinística das provas do projeto (sem rede, só stdlib).

Confere que a execução gerou os artefatos e que eles são internamente coerentes:
  samples/demo_report.json     relatório estruturado produzido pelo pipeline
  samples/demo_evidencia.json  métricas medidas nessa execução

A execução completa (pipeline real) é reproduzível por
`python scripts/run_demo_execution.py`. Este verificador existe para o registro
de portfólio conferir as provas sem depender de torch/Qdrant/LLM.

Sai 0 se tudo confere; 1 com a razão caso contrário.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "samples" / "demo_evidencia.json"
REP = ROOT / "samples" / "demo_report.json"


def _falha(msg: str) -> int:
    print("FALHOU:", msg)
    return 1


def main() -> int:
    if not EV.exists() or not REP.exists():
        return _falha("artefatos ausentes (corra scripts/run_demo_execution.py)")

    ev = json.loads(EV.read_text(encoding="utf-8"))
    rep = json.loads(REP.read_text(encoding="utf-8"))
    r = rep.get("report") or {}

    checks = [
        (ev.get("clausulas") == 8, "clausulas != 8"),
        (ev.get("findings") == 7, "findings != 7"),
        (ev.get("evidencia_verbatim_ok") is True, "evidencia verbatim não provada"),
        (r.get("risk_level") == "CRITICAL", "risco global != CRITICAL"),
        (len(r.get("findings", [])) == ev.get("findings"), "findings divergem entre arquivos"),
        (all((f.get("clause") or "").startswith('"') for f in r.get("findings", [])),
         "achado sem citação entre aspas"),
        (ev.get("criticos", 0) >= 1, "nenhum achado crítico"),
    ]
    for ok, motivo in checks:
        if not ok:
            return _falha(motivo)

    print("OK: %d cláusulas, %d achados (%d críticos), risco %s, evidência verbatim."
          % (ev["clausulas"], ev["findings"], ev["criticos"], ev["risco_global"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
