# Changelog

Formato: [SemVer](https://semver.org/lang/pt-BR/). Datas em AAAA-MM-DD.

## [1.1.0] - 2026-12-09

### Adicionado
- **Modo de demonstração offline e determinístico** (`scripts/run_demo_execution.py`):
  roda o pipeline real (extração → chunking → indexação → triagem → agente →
  revisor → guardrail → relatório) sem rede, sem LLM remoto e sem Qdrant, trocando
  apenas as folhas não-determinísticas (cliente LLM e vector store em memória).
  Gera `samples/demo_report.json` e `samples/demo_evidencia.json`.
- **Verificador leve de provas** (`scripts/verify_demo.py`), sem dependências de ML,
  usado pelo registro de portfólio.
- `tests/test_demo_execution.py`: garante 8 cláusulas, 7 achados, política correta
  por cláusula e evidência verbatim.

### Corrigido
- **`rag/vector_store.py`**: `client.search()` foi removido no qdrant-client ≥1.15;
  passou a usar `query_points()` (mantendo compatibilidade com versões antigas) e
  `client.delete(points_selector=PointIdsList(...))` no lugar de `delete_points`.
  Sem isto, a ferramenta RAG do agente e a purga de TTL quebravam na versão nova.
- **`agents/audit_agent.py`**: `structured_kwargs` deixava de passar o schema a
  provedores OpenAI-compatíveis, e o Agno 3.3 exige `output_schema` para devolver
  `resp.content` validado. O conflito `tools` × saída-estruturada-nativa é resolvido
  desligando `supports_native_structured_outputs` (já feito em `_build_model`).
- Captura local anterior travava no passo de embeddings/LLM (documento eterno em
  `PROCESSING`, 0 relatórios). O modo demo elimina essa dependência frágil.

## [1.0.0] - 2026-12-06

- Versão inicial: pipeline event-driven (S3 → EventBridge → Lambda → SQS),
  OCR (Textract/pdfplumber), RAG (Qdrant + embeddings locais), triagem
  scikit-learn, dois agentes Agno, API FastAPI, multi-tenant, webhook assinado,
  observabilidade e deploy Docker/ECR.
