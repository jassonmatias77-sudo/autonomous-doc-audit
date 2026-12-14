"""Retreina o classificador de risco com o histórico de findings do PostgreSQL."""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from app.db import repository
from app.ml.risk_classifier import MODEL_PATH, retrain


async def main() -> None:
    samples = await repository.get_training_samples()
    if not samples:
        print("nenhum finding histórico disponível; mantendo modelo semente")
        return
    n = retrain(samples)
    print(f"{n} amostras de histórico incorporadas; modelo salvo em {MODEL_PATH}")


if __name__ == "__main__":
    asyncio.run(main())
