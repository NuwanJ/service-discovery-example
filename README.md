# Service Discovery Example (FastAPI)

Minimal FastAPI example that shows how a service can register itself with a registry and be discovered by other services. Uses `fastapi`, `uvicorn[standard]`, and `httpx`.

## Prerequisites

- Python 3.10+
- [`uv`](https://github.com/astral-sh/uv) installed (or see fallback below)

## Install dependencies (uv preferred)

```bash
uv sync  # creates .venv and installs declared deps
```

If `uv` is not available, you can install it inside a virtualenv and then run `uv sync`:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install uv
uv sync
```

Pip-only fallback (no uv):

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

## Run the registry

```bash
uv run uvicorn registry:app --reload --port 8000
```

- Health: `curl http://localhost:8000/health`
- Discover services: `curl http://localhost:8000/discover/worker-service`

## Run the self-registering worker services

In a second terminal (venv optional because `uv run` will use `.venv`):

```bash
export REGISTRY_URL=http://localhost:8000
export SERVICE_NAME=worker-service-a
export SERVICE_HOST=localhost
export SERVICE_PORT=8001
uv run uvicorn worker_service_a:app --reload --port $SERVICE_PORT
```

Launch a second worker instance on a different port (and default name `worker-service-b`):

```bash
export REGISTRY_URL=http://localhost:8000
export SERVICE_NAME=worker-service-b
export SERVICE_HOST=localhost
export SERVICE_PORT=8002
uv run uvicorn worker_service_b:app --reload --port $SERVICE_PORT
```

- Health: `curl http://localhost:8001/health`
- Sample work endpoint: `curl http://localhost:8001/work`

The worker registers itself with the registry on startup, sends heartbeats to refresh its TTL, and deregisters on shutdown.

Registry state persists locally to `registry_data.json` (ignored by git) so active registrations survive a registry restart until their TTLs expire.

## Discover the workers

Once the workers are running, query the registry for available instances:

```bash
curl http://localhost:8000/discover/worker-service-a
```

Response includes the worker URL and metadata:

```json
[
  {
    "service_name": "worker-service-a",
    "url": "http://localhost:8001",
    "metadata": {"team": "example", "env": "local"},
    "expires_at": "2024-01-01T12:00:00Z"
  }
]
```

List all registered services with their discovery link and active instances:

```bash
curl http://localhost:8000/services
```

Example response:

```json
[
  {
    "service_name": "worker-service-a",
    "discover_url": "/discover/worker-service",
    "instances": [
      {
        "service_name": "worker-service-a",
        "url": "http://localhost:8001",
        "metadata": {"team": "example", "env": "local"},
        "expires_at": "2024-01-01T12:00:00Z"
      }
    ]
  }
]
```

## What each component does

- `registry.py`: Registry with JSON persistence (`registry_data.json`) and endpoints to register, heartbeat (refresh TTL), deregister, discover instances, and list all services.
- `worker_service_a.py` / `worker_service_b.py`: FastAPI services that self-register on startup, keep registration alive with heartbeats, and deregister on shutdown.

## Tuning (environment variables)

- `REGISTRY_URL` – registry base URL (default `http://localhost:8000`)
- `SERVICE_NAME` – logical service name (default `worker-service`)
- `SERVICE_HOST` / `SERVICE_PORT` – how the registry should reach this service (default `localhost`/`8001`)
- `TTL_SECONDS` – registration time-to-live (default `30`)
- `HEARTBEAT_INTERVAL` – how often to refresh TTL (default `20`)

## Optional: manual registration via HTTP

You can manually register any service without running `worker_service.py`:

```bash
curl -X POST http://localhost:8000/register \
  -H 'Content-Type: application/json' \
  -d '{"service_name":"other-api","host":"localhost","port":9000,"ttl_seconds":45}'
```

To remove it:

```bash
curl -X DELETE "http://localhost:8000/deregister?service_name=other-api&host=localhost&port=9000"
```
