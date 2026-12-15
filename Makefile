SHELL := /usr/bin/env bash
.DEFAULT_GOAL := help

COMPOSE ?= docker compose
PROFILES ?= core,data,agents,observability
export COMPOSE_PROFILES ?= $(PROFILES)
COMPOSE_FILES ?= -f docker-compose.yml
COMPOSE_CMD := $(COMPOSE) $(COMPOSE_FILES)
PYTHON ?= python3

.PHONY: help ensure-env check-llm-env models up verify test stop status logs ps

help:
	@printf '%s\n' \
	  'Targets:' \
	  '  make models   Tai mo hinh embedding vao ./models (idempotent)' \
	  '  make up       Tao .env, chay models, khoi dong stack va cho san sang' \
	  '  make test     Chay bo test chap nhan (tests/run_acceptance.py)' \
	  '  make verify   Kiem tra suc khoe he thong va cac checkpoint' \
	  '  make stop     Dung stack, giu volume' \
	  '  make status   Xem trang thai container' \
	  '  make logs     Xem log tat ca service'

ensure-env:
	@./scripts/init-env.sh

check-llm-env: ensure-env
	@test -f .llm.env || { echo "Thieu .llm.env. Sao chep .llm.env.example -> .llm.env va dien LLM_API_KEY/LLM_MODEL (chmod 600)." >&2; exit 1; }
	@grep -qE '^LLM_API_KEY=.+$$' .llm.env || { echo "Thieu LLM_API_KEY trong .llm.env" >&2; exit 1; }
	@grep -qE '^LLM_MODEL=.+$$' .llm.env || { echo "Thieu LLM_MODEL trong .llm.env" >&2; exit 1; }
	@chmod 600 .llm.env

models:
	@./scripts/download-models.sh

up: check-llm-env models
	@docker pull python:3.12-slim >/dev/null 2>&1 || true
	$(COMPOSE_CMD) up -d --build --remove-orphans
	@./scripts/provision-keys.sh
	@./scripts/wait-ready.sh

test:
	@./scripts/run-tests.sh

verify:
	@./scripts/verify.sh

stop:
	$(COMPOSE_CMD) down --remove-orphans

status:
	$(COMPOSE_CMD) ps

ps: status

logs:
	$(COMPOSE_CMD) logs --tail=200 -f
