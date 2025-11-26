.PHONY: install registry worker-a worker-b

ENV_REGISTRY := .env.registry
ENV_WORKER_A := .env.worker_a
ENV_WORKER_B := .env.worker_b

install:
	uv sync

registry:
	set -a; . $(ENV_REGISTRY); set +a; \
	uv run uvicorn registry:app --reload --host $${HOST:-0.0.0.0} --port $${PORT:-8000}

worker-a:
	set -a; . $(ENV_WORKER_A); set +a; \
	uv run uvicorn worker_service_a:app --reload --host $${SERVICE_HOST:-0.0.0.0} --port $${SERVICE_PORT:-8001}

worker-b:
	set -a; . $(ENV_WORKER_B); set +a; \
	uv run uvicorn worker_service_b:app --reload --host $${SERVICE_HOST:-0.0.0.0} --port $${SERVICE_PORT:-8002}
