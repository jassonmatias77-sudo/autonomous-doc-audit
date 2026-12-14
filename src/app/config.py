"""Configurações centrais da aplicação (12-Factor: tudo via env)."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="AUDIT_", extra="ignore")

    # AWS
    aws_region: str = "us-east-1"
    aws_endpoint_url: str | None = None  # None = AWS real; http://localstack:4566 em dev
    s3_bucket: str = "audit-documents"
    sqs_queue_name: str = "audit-processing-queue"
    eventbus_name: str = "audit-events"

    # Vector store
    qdrant_url: str = "http://localhost:6333"
    qdrant_local_path: str = ""  # modo embedded: QdrantClient(path=...) sem servidor
    qdrant_collection: str = "compliance_kb"
    embedding_model: str = "paraphrase-multilingual-MiniLM-L12-v2"
    embedding_dim: int = 384

    # Banco relacional
    database_url: str = "postgresql+asyncpg://audit:audit@localhost:5432/audit"

    # LLM
    llm_provider: str = "gemini"  # gemini | openai
    gemini_api_key: str = ""
    openai_api_key: str = ""
    llm_model: str = "gemini-2.0-flash"
    llm_base_url: str = ""  # endpoint OpenAI-compatível (ex.: Ollama http://127.0.0.1:11434/v1)

    # OCR: textract | local | auto
    ocr_provider: str = "auto"

    max_retries: int = 3
    sqs_poll_seconds: int = 20
    sqs_max_messages: int = 1
    log_level: str = "INFO"

    # Agente revisor adversarial (desafiar findings antes do relatório final)
    enable_reviewer: bool = True

    # Webhook assinado de conclusão (vazio = desabilitado)
    webhook_url: str = ""
    webhook_secret: str = ""

    # Multi-tenancy
    default_tenant: str = "default"
    chunk_ttl_days: int = 90  # 0 = chunks nunca expiram

    # Observabilidade
    otel_endpoint: str = ""   # ex.: otel-collector:4317; vazio = só logs
    emf_enabled: bool = False  # métricas EMF no stdout para o CloudWatch Agent

    # Segurança de borda
    require_api_key: bool = False  # False mantém o demo local aberto


@lru_cache
def get_settings() -> Settings:
    return Settings()
