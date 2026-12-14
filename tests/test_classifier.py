from app.ml.risk_classifier import triage, urgency_from_risk


def test_clausula_critica_detectada():
    t = triage("cessão total de propriedade intelectual sem compensação")
    assert t["risk_level"] == "CRITICAL"


def test_clausula_de_baixo_risco():
    t = triage("reajuste anual pelo IPCA")
    assert t["risk_level"] == "LOW"


def test_urgencia_mapeada():
    assert urgency_from_risk("CRITICAL") == "critical"
    assert urgency_from_risk("MEDIUM") == "normal"
