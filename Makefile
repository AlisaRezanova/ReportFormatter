COMPOSE = docker compose -f infrastr/docker-compose.yaml --env-file .env

-include .env.deploy
DEPLOY_USER ?= root
DEPLOY_PORT ?= 22
DEPLOY_KEY ?= $(HOME)/.ssh/reportformatter_vps
DEPLOY_PATH ?= /opt/reportformatter
export DEPLOY_HOST DEPLOY_USER DEPLOY_PORT DEPLOY_KEY DEPLOY_PATH SITE_ADDRESS

.PHONY: dev down logs db reset migration migrate deploy

dev:
	$(COMPOSE) up --build -d
	cd frontend && npm run dev

down:
	$(COMPOSE) down

logs:
	$(COMPOSE) logs -f

db:
	$(COMPOSE) up -d db

reset:
	$(COMPOSE) down -v

# usage: make migration m="add users rules issues"
migration:
	cd backend && .venv/bin/alembic revision --autogenerate -m "$(m)"

migrate:
	cd backend && .venv/bin/alembic upgrade head

deploy:
	@bash infrastr/deploy.sh
