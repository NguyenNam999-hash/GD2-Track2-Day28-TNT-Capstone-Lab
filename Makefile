SHELL := /usr/bin/env bash
.DEFAULT_GOAL := help

COMPOSE ?= docker compose
PROFILES ?= core,data,agents,observability
export COMPOSE_PROFILES ?= $(PROFILES)
COMPOSE_FILES ?= -f docker-compose.yml
COMPOSE_CMD := $(COMPOSE) $(COMPOSE_FILES)
PYTHON ?= python3
LLM_SETUP ?= check-llm-env

.PHONY: help ensure-env check-llm-env models up up-qwen verify test test-qwen stop status logs ps

help:
	@printf '%s\n' \
	  'Targets:' \
	  '  make models   Tai mo hinh embedding vao ./models (idempotent)' \
	  '  make up       Tao .env, chay models, khoi dong stack va cho san sang' \
	  '  make up-qwen  Khoi dong stack voi Qwen cuc bo' \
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

up: $(LLM_SETUP) models
	@docker image inspect python:3.12-slim >/dev/null 2>&1 || docker pull python:3.12-slim
	$(COMPOSE_CMD) up -d --build --remove-orphans
	@COMPOSE="$(COMPOSE_CMD)" ./scripts/provision-keys.sh
	@COMPOSE="$(COMPOSE)" COMPOSE_FILES="$(COMPOSE_FILES)" ./scripts/wait-ready.sh

up-qwen:
	$(MAKE) up LLM_SETUP=ensure-env COMPOSE_FILES="$(COMPOSE_FILES) -f compose.qwen.yml" COMPOSE_PROFILES="$(COMPOSE_PROFILES),qwen"

test:
	@ACCEPTANCE_COMPOSE="$(COMPOSE_CMD)" ./scripts/run-tests.sh

test-qwen:
	$(MAKE) test COMPOSE_FILES="$(COMPOSE_FILES) -f compose.qwen.yml" COMPOSE_PROFILES="$(COMPOSE_PROFILES),qwen"

verify:
	@./scripts/verify.sh

stop:
	$(COMPOSE_CMD) down --remove-orphans

status:
	$(COMPOSE_CMD) ps

ps: status

logs:
	$(COMPOSE_CMD) logs --tail=200 -f
