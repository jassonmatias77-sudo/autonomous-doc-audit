# Autonomous Document Audit & Risk Analysis

**Sistema Autônomo de Auditoria Documental e Análise de Risco — RAG + Multi-Agentes Event-Driven**

Recebe documentos complexos (contratos em PDF, notas fiscais), extrai texto e tabelas
(AWS Textract), indexa em banco vetorial (Qdrant), aciona um agente autônomo (Agno)
que audita cláusulas contra as políticas internas de compliance e publica relatórios
estruturados consultáveis via API FastAPI.

---

## Arquitetura

```mermaid
flowchart TD
    U["Upload de PDF<br/>POST /api/v1/documents"] -->|boto3 PUT| S3[("S3<br/>audit-documents")]
    S3 -->|ObjectCreated| EB["EventBridge<br/>document-upload-rule"]
    EB --> L["Lambda: audit-trigger"]
    L -->|SendMessage| SQS[["SQS<br/>audit-processing-queue"]]
    SQS --> W["Worker (async consumer)"]
    W --> TX["Textract OCR + tabelas<br/>(fallback local: pdfplumber)"]
    TX --> CH["Chunking ciente de<br/>cláusulas + embeddings locais<br/>(sentence-transformers)"]
    CH --> Q[("Qdrant<br/>compliance_kb")]
    W --> CL["scikit-learn<br/>triagem de risco/urgência"]
    CL --> AG["Agente Agno<br/>CoT + tool calling +<br/>structured output"]
    Q -.->|busca semântica| AG
    PG[("PostgreSQL<br/>regras + relatórios")] -.->|consulta SQL| AG
    AG -->|JSON estruturado| PG
    PG --> API["FastAPI<br/>GET /documents/{id}/report"]
    API --> SW["Swagger / clientes"]
    W -->|evento de conclusão| EB
```

### Por que essa arquitetura

- **Event-driven**: S3 → EventBridge → Lambda → SQS desacopla ingestão de processamento. Picos de upload não travam a API; a fila garante retry com `VisibilityTimeout` e DLQ é trivial de adicionar.
- **Triagem barata antes do LLM**: TF-IDF + Regressão Logística classifica urgência por centavo; o LLM só roda no que a triagem seleciona.
- **RAG como fonte da verdade**: o agente é proibido por prompt de concluir conformidade sem consultar a base vetorial — guardrail anti-alucinação com citação obrigatória de trecho do documento.
- **Structured outputs**: o relatório final é validado por schema Pydantic (`output_schema` do Agno), garantindo JSON consumível pelo pipeline e pelo banco (JSONB).
- **Rodável 100% local**: LocalStack emula S3/SQS/EventBridge/Lambda; Textract (Pro no LocalStack) tem fallback `pdfplumber` com a mesma interface. Qualquer pessoa clona o repo e roda a arquitetura inteira sem custo.

## Stack (mapeamento)

| Requirement | Implementação |
|---|---|
| Python + agentes autônomos | Agno (tool calling, structured output) — `src/app/agents/` |
| Transformers / scikit-learn | embeddings locais (`sentence-transformers`) + triagem de risco (`TF-IDF + LogisticRegression`) |
| AWS S3 / EventBridge / SQS / Lambda / Textract / ECR | `src/app/aws/clients.py`, `lambda_handler.py`, `ocr/extractor.py`; deploy da imagem via ECR (instruções abaixo) |
| LocalStack | `docker-compose.yml` + `scripts/localstack/init.sh` |
| RAG + banco vetorial | Qdrant (`compliance_kb`) com políticas de compliance indexadas |
| Relacional | PostgreSQL (`documents`, `compliance_rules`, `audit_reports`) via SQLAlchemy async |
| API REST | FastAPI assíncrona + Pydantic v2 + `httpx` nos clients |
| Deployment | Docker multi-stage + `docker-compose` |
| LLM + prompt engineering | Gemini/OpenAI, Chain-of-Thought, guardrails e schema estruturado (`src/app/llm/prompts.py`) |

## Estrutura

```
autonomous-doc-audit/
├── docker-compose.yml          # LocalStack + Qdrant + Postgres + API + Worker
├── Dockerfile                  # multi-stage; imagem vai para o ECR
├── Makefile
├── requirements.txt
├── .env.example
├── sql/init.sql
├── scripts/
│   ├── localstack/init.sh      # cria bucket, fila e event bus no boot
│   ├── deploy_lambda.sh        # registra a Lambda de gatilho
│   ├── make_sample_pdf.py      # contrato sintético de demo
│   ├── seed_rules.py           # políticas de compliance no Postgres + Qdrant
│   └── demo.py                 # upload → poll → relatório
├── src/app/
│   ├── config.py               # pydantic-settings (12-Factor)
│   ├── main.py                 # FastAPI factory + bootstrap
│   ├── api/{routes,schemas}.py
│   ├── aws/clients.py          # boto3 com endpoint override
│   ├── ocr/{extractor,chunking}.py
│   ├── rag/{embeddings,vector_store,policy_docs}.py
│   ├── ml/risk_classifier.py
│   ├── agents/{audit_agent,tools}.py
│   ├── llm/prompts.py
│   ├── db/repository.py        # SQLAlchemy async
│   └── workers/{sqs_worker,lambda_handler}.py
└── tests/
```

## Quickstart (sem custo, tudo local)

```bash
git clone <repo>
cd autonomous-doc-audit
cp .env.example .env           # preencha AUDIT_GEMINI_API_KEY (ou use openai)
docker compose up --build -d
python scripts/demo.py         # gera o PDF de demo, upload, relatório no final
```

- API com Swagger: `http://localhost:8000/docs`
- Fila de eventos: `aws --endpoint-url http://localhost:4566 sqs receive-message --queue-url $(aws --endpoint-url http://localhost:4566 sqs get-queue-url --queue-name audit-processing-queue --region us-east-1 --query 'QueueUrl' --output text)`
- Logs do pipeline: `docker compose logs -f worker`

### Modo de demonstração offline (sem nuvem, sem LLM, sem Qdrant)

Para provar o pipeline inteiro numa máquina sem Ollama/rede, há um executor
determinístico que roda **o mesmo código** do worker (extração → chunking →
indexação → triagem → agente auditor → guardrail de evidência → relatório),
trocando só as duas fontes não-determinísticas (cliente LLM e vector store):

```bash
pip install pdfplumber pypdf                 # subset mínimo
python scripts/run_demo_execution.py         # gera samples/demo_report.json + demo_evidencia.json
python scripts/verify_demo.py                # confere as provas (stdlib)
```

Resultado medido no contrato de demonstração (`samples/contrato_demo.pdf`):

| Métrica | Valor |
|---|---|
| Cláusulas auditadas | 8 |
| Políticas de compliance indexadas | 8 |
| Achados | 7 (3 críticos, 3 altos, 1 médio) |
| Risco global | **CRITICAL** |
| Citação verbatim no documento | 7/7 (100%) |
| Cláusula sem regra aplicável (não gera achado) | 1 (OBJETO) |

> O executor **não** devolve uma resposta decorada: ele percorre o texto cláusula
> a cláusula, consulta a base de políticas e só emite achado com citação textual —
> a mesma regra que o guardrail `consistency_check` aplica em produção.

### Rodando na AWS real

1. Faça push da imagem para o ECR e use a task/service correspondente para API e worker:
   ```bash
   aws ecr create-repository --repository-name autonomous-doc-audit
   docker tag autonomous-doc-audit <account>.dkr.ecr.us-east-1.amazonaws.com/autonomous-doc-audit:latest
   docker push <account>.dkr.ecr.us-east-1.amazonaws.com/autonomous-doc-audit:latest
   ```
2. Deixe `AUDIT_AWS_ENDPOINT_URL` vazio no `.env` (usa endpoints reais).
3. Deploy da Lambda + regra EventBridge apontando para o bucket, e ative o Textract
   (o modo `auto` passa a usar Textract quando o endpoint é a AWS).

## Guardrails de prompt

O agente opera sob regras invioláveis (`src/app/llm/prompts.py`):
1. Toda conclusão de conformidade exige chamada de ferramenta (`search_compliance_kb`).
2. Cada finding transcreve o trecho do documento; sem trecho, sem finding.
3. Política não encontrada ⇒ reportado explicitamente; proibido inventar regra/lei.
4. Raciocínio passo a passo antes do JSON final (CoT).
5. Saída estritamente aderente ao schema (`AuditReportSchema`).

## Implementado (roadmap concluído)

- **DLQ + redrive**: `scripts/localstack/init.sh` cria `audit-processing-dlq` e a fila
  principal com `RedrivePolicy` (`maxReceiveCount=3`). Após 3 falhas, a mensagem
  migra para a DLQ — nada se perde.
- **Alarmes CloudWatch**: `scripts/setup_alarms.sh` registra alarmes de overflow da
  DLQ e de backlog da fila principal com notificação SNS.
- **Agente revisor adversarial**: `src/app/agents/reviewer.py` roda um segundo
  agente Agno que desafia cada finding contra o texto do documento. Completa um
  guardrail determinístico (`consistency_check`): findings sem citação textual são
  descartados e o `risk_level` global é elevado à severidade máxima sobrevivente.
  Toggle: `AUDIT_ENABLE_REVIEWER`.
- **Retreinamento do classificador com histórico**: `scripts/retrain_classifier.py`
  lê findings do PostgreSQL (`jsonb_array_elements`), retreina o pipeline TF-IDF +
  LogisticRegression com semente + histórico e persiste em `model/risk_model.joblib`
  (volume compartilhado entre API e worker no compose). `make retrain`.
- **CI (GitHub Actions)**: `.github/workflows/ci.yml` — job de testes com subset
  leve de deps, build e push da imagem ao ECR em `main` (OIDC via `vars`).
- **Webhook de conclusão assinado**: `src/app/notifications/webhook.py` entrega o
  evento de conclusão via HTTP com assinatura HMAC-SHA256 no header
  `X-Audit-Signature` (corpo bruto, `verify_signature` no receptor) e retry.
  Falha de entrega não derruba o pipeline. Config: `AUDIT_WEBHOOK_URL` e
  `AUDIT_WEBHOOK_SECRET`.
- **Observabilidade por passo**: `src/app/observability.py` instrumenta OCR,
  indexação e agente com spans OpenTelemetry quando disponíveis, degradando para
  log estruturado (`step`, `duration_ms`, `ok`) sem quebrar o pipeline.
- **Multi-tenancy**: tenant propagado da API (`POST /documents`) ao evento, à fila,
  ao payload do Qdrant (filtro `build_filter`) e ao PostgreSQL (`tenant` em
  `documents`, `compliance_rules` com PK `(tenant, rule_code)` e `audit_reports`,
  com migração `ADD COLUMN IF NOT EXISTS`). Ferramentas do agente recebem `tenant`
  e o prompt ordena usá-lo em toda consulta. `AUDIT_DEFAULT_TENANT` é o padrão.
- **Exportadores OTel + dashboard CloudWatch**: `init_tracing()` configura exporter
  OTLP (`AUDIT_OTEL_ENDPOINT`) para spans de OCR/indexação/agente; `AUDIT_EMF_ENABLED`
  emite métricas Embedded Metric Format no stdout (`audit-pipeline`, p50 de
  `duration_ms` por tenant/step) para o CloudWatch Agent; `make dashboard` cria o
  painel de latência + DLQ + backlog (`scripts/setup_dashboard.sh`).
- **API keys por tenant**: `src/app/api/auth.py` — dependência `current_caller`
  valida o header `X-API-Key` contra hash SHA-256 na tabela `api_keys`;
  `enforce_tenant` bloqueia acesso cross-tenant em upload, relatório e listagem
  (`AUDIT_REQUIRE_API_KEY=true` liga a borda; keys geradas com `make key TENANT=acme`).
- **TTL de chunks**: `src/app/rag/ttl.py` + payload `expires_at` no Qdrant;
  `vector_store.delete_expired(tenant)` purga documentos sensíveis expirados
  (`AUDIT_CHUNK_TTL_DAYS`, padrão 90; purgado automaticamente no worker a cada lote).

**Roadmap concluído.** Itens de produção futuros (fora do escopo do portfólio):
integrar SSO OIDC/Cognito na borda, criptografia KMS do webhook secret,
dashboards de SLA por tenant.
