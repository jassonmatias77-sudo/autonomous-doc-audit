from app.agents.reviewer import consistency_check


def _report(findings, risk="LOW"):
    return {"risk_level": risk, "urgency": "normal", "summary": "s",
            "findings": findings, "recommendations": []}


def _finding(clause, severity="HIGH"):
    return {"clause": clause, "rule_code": "CMP-001", "severity": severity,
            "rationale": "r", "recommended_action": "a"}


def test_finding_sem_citacao_textual_e_removido():
    out = consistency_check(_report([_finding("clausula 3 sem aspas")]),
                            {"risk_level": "MEDIUM", "score": 0.9})
    assert out["findings"] == []
    assert out["review"]["dropped_findings"] == 1


def test_risk_global_elevado_a_severidade_maxima():
    f = _finding('"cessão de PI sem compensação"', severity="CRITICAL")
    out = consistency_check(_report([f], risk="MEDIUM"),
                            {"risk_level": "MEDIUM", "score": 0.9})
    assert len(out["findings"]) == 1
    assert out["risk_level"] == "CRITICAL"
    assert out["urgency"] == "critical"


def test_evidencia_com_aspas_portugueses_preservada():
    f = _finding('"multa de 20%"', severity="HIGH")
    out = consistency_check(_report([f], risk="HIGH"),
                            {"risk_level": "LOW", "score": 0.5})
    assert out["risk_level"] == "HIGH"
