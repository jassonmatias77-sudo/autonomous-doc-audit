.PHONY: up down build test seed demo retrain key dashboard

up:            ## Sobe LocalStack, Qdrant, Postgres, API e Worker
	docker compose up --build -d

down:          ## Derruba tudo e remove volumes
	docker compose down -v

build:         ## Build da imagem; para publicar no ECR: veja README §ECR
	docker build -t autonomous-doc-audit .

test:          ## Testes unitários
	PYTHONPATH=src python -m pytest tests -q

seed:          ## Semeia políticas de compliance (API rodando faz bootstrap; este é para dev local)
	PYTHONPATH=src python scripts/seed_rules.py

demo:          ## Envia o PDF de demo e mostra o relatório final
	PYTHONPATH=src python scripts/demo.py

retrain:       ## Retreina o classificador com o histórico de findings do Postgres
	PYTHONPATH=src python scripts/retrain_classifier.py

key:           ## Gera API key por tenant: make key TENANT=acme
	python scripts/create_api_key.py $(TENANT)

dashboard:     ## Cria o dashboard CloudWatch (EMF + DLQ + backlog)
	bash scripts/setup_dashboard.sh
