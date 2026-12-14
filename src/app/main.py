"""FastAPI application factory + bootstrap (schema, coleção vetorial, políticas seed)."""
import logging

from fastapi import FastAPI

from app.api.routes import router
from app.config import get_settings
from app.db import repository
from app.rag import vector_store
from app.rag.policy_docs import POLICY_RULES

log = logging.getLogger("audit.api")


async def bootstrap() -> None:
    await repository.ensure_schema()
    vector_store.ensure_collection()
    n = await repository.seed_rules(POLICY_RULES)
    vector_store.add_policy_rules(POLICY_RULES)
    log.info("bootstrap: %d políticas de compliance registradas", n)


def create_app() -> FastAPI:
    app = FastAPI(
        title="Autonomous Document Audit & Risk Analysis",
        description="RAG + Multi-Agentes Event-Driven (S3 -> EventBridge -> Lambda -> SQS).",
        version="1.0.0",
    )
    app.include_router(router)

    @app.on_event("startup")
    async def _startup():
        logging.basicConfig(level=get_settings().log_level)
        try:
            await bootstrap()
        except Exception as exc:  # API sobe mesmo se Qdrant/DB ainda não estiverem prontos
            log.warning("bootstrap adiado: %s", exc)

    return app


app = create_app()
