"""Classificador prévio de risco/urgência com scikit-learn (triagem barata antes do LLM).

Modelo TF-IDF + Regressão Logística. Inicialmente treinado com amostras semente;
`retrain()` incorpora o histórico de findings do PostgreSQL (scripts/retrain_classifier.py)
e persiste o modelo em joblib para o worker carregar no boot.
"""
import logging
from functools import lru_cache
from pathlib import Path

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline

log = logging.getLogger("audit.classifier")

LABELS = ["LOW", "MEDIUM", "HIGH", "CRITICAL"]

# Local de persistência do modelo retreinado (volume compartilhado no compose).
MODEL_PATH = Path("model/risk_model.joblib")

# Dataset semente rotulado (PT-BR) — suficiente para demonstrar a triagem.
_SEED = [
    ("multa de 2% em caso de atraso de pagamento", "LOW"),
    ("reajuste anual pelo IPCA", "LOW"),
    ("prazo de aviso prévio de 30 dias", "LOW"),
    ("confidencialidade por 24 meses após término", "MEDIUM"),
    ("subcontratação sem autorização expressa", "MEDIUM"),
    ("renovação automática por igual período", "MEDIUM"),
    ("responsabilidade solidária por dados pessoais (LGPD)", "HIGH"),
    ("multa de 20% do valor do contrato por descumprimento", "HIGH"),
    ("auditoria e acesso a registros a qualquer momento", "HIGH"),
    ("cláusula de não concorrência de 5 anos em todo o território nacional", "HIGH"),
    ("garantia de remuneração mínima vitalícia", "CRITICAL"),
    ("cessão de propriedade intelectual sem compensação", "CRITICAL"),
    ("foro em jurisdição estrangeira com lei aplicável não definida", "CRITICAL"),
    ("pagamento antecipado de 100% do valor sem garantia de execução", "CRITICAL"),
    ("rescisão sem multa e sem aviso prévio por parte da contratante", "CRITICAL"),
    ("isenção total de responsabilidade do fornecedor por danos", "CRITICAL"),
]


def _fit(samples: list[tuple[str, str]]) -> Pipeline:
    pipe = Pipeline([
        ("tfidf", TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)),
        ("clf", LogisticRegression(max_iter=1000)),
    ])
    texts = [t for t, _ in samples]
    labels = [l for _, l in samples]
    pipe.fit(texts, labels)
    return pipe


@lru_cache(maxsize=1)
def get_classifier() -> Pipeline:
    """Carrega o modelo retreinado do disco quando existir; senão, o modelo semente."""
    if MODEL_PATH.exists():
        log.info("classificador: carregando modelo retreinado de %s", MODEL_PATH)
        return joblib.load(MODEL_PATH)
    return _fit(_SEED)


def retrain(samples: list[tuple[str, str]]) -> int:
    """Retreina semente + histórico do PostgreSQL e persiste em MODEL_PATH.

    Retorna o número de amostras de histórico incorporadas.
    """
    valid = [(t, l) for t, l in samples if t.strip() and l in LABELS]
    if not valid:
        log.info("retrain: nenhuma amostra de histórico válida")
        return 0
    pipe = _fit(_SEED + valid)
    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(pipe, MODEL_PATH)
    get_classifier.cache_clear()
    log.info("retrain: %d amostras incorporadas, modelo salvo em %s", len(valid), MODEL_PATH)
    return len(valid)


def triage(text: str) -> dict:
    """Retorna risco previsto e a probabilidade da classe prevista."""
    pipe = get_classifier()
    proba = pipe.predict_proba([text])[0]
    idx = int(proba.argmax())
    level = pipe.classes_[idx]
    score = float(proba[idx])
    log.info("triagem: level=%s score=%.3f", level, score)
    return {"risk_level": str(level), "score": round(score, 4)}


def urgency_from_risk(risk_level: str) -> str:
    return {"LOW": "normal", "MEDIUM": "normal", "HIGH": "high", "CRITICAL": "critical"}[risk_level]
