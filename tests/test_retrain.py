import app.ml.risk_classifier as rc


def test_retrain_persiste_e_classifica_amostra_de_historigo(tmp_path, monkeypatch):
    monkeypatch.setattr(rc, "MODEL_PATH", tmp_path / "risk_model.joblib")
    n = rc.retrain([("pagamento antecipado de 95% do valor sem escrow", "CRITICAL")])
    assert n == 1
    assert (tmp_path / "risk_model.joblib").exists()
    t = rc.triage("pagamento antecipado de 95% do valor sem escrow")
    assert t["risk_level"] == "CRITICAL"


def test_retrain_ignora_amostras_invalidas(tmp_path, monkeypatch):
    monkeypatch.setattr(rc, "MODEL_PATH", tmp_path / "m.joblib")
    assert rc.retrain([("", "LOW"), ("texto", "INVENTADO")]) == 0
    assert not (tmp_path / "m.joblib").exists()
