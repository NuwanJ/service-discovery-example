"""
Simple in-memory service registry implemented with FastAPI.

Endpoints:
- POST /register: Add or refresh a service instance with a TTL.
- POST /heartbeat: Alias for /register to refresh TTL without changing metadata.
- DELETE /deregister: Remove a specific service instance.
- GET /discover/{service_name}: List active instances for a service.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field


class ServiceRegistration(BaseModel):
    service_name: str = Field(..., examples=["orders-api"])
    host: str = Field(..., examples=["localhost"])
    port: int = Field(..., examples=[8001])
    ttl_seconds: int = Field(30, gt=0, lt=24 * 60 * 60)
    metadata: Dict[str, str] = Field(default_factory=dict)


class ServiceInstance(BaseModel):
    service_name: str
    url: str
    metadata: Dict[str, str]
    expires_at: datetime


class ServiceSummary(BaseModel):
    service_name: str
    discover_url: str
    instances: List[ServiceInstance]


class ServiceRegistry:
    def __init__(self, storage_path: str = "registry_data.json") -> None:
        self._services: Dict[str, List[ServiceInstance]] = {}
        self._storage = Path(storage_path)
        self._load()

    def _load(self) -> None:
        if not self._storage.exists():
            return
        try:
            data = json.loads(self._storage.read_text())
        except json.JSONDecodeError:
            return

        now = datetime.now(timezone.utc)
        for name, entries in data.items():
            instances: List[ServiceInstance] = []
            for entry in entries:
                expires_at = datetime.fromisoformat(entry["expires_at"])
                if expires_at.tzinfo is None:
                    expires_at = expires_at.replace(tzinfo=timezone.utc)
                if expires_at <= now:
                    continue
                instances.append(
                    ServiceInstance(
                        service_name=entry["service_name"],
                        url=entry["url"],
                        metadata=entry.get("metadata", {}),
                        expires_at=expires_at,
                    )
                )
            if instances:
                self._services[name] = instances

    def _persist(self) -> None:
        payload = {
            name: [
                {
                    "service_name": instance.service_name,
                    "url": instance.url,
                    "metadata": instance.metadata,
                    "expires_at": instance.expires_at.isoformat(),
                }
                for instance in instances
            ]
            for name, instances in self._services.items()
        }
        self._storage.write_text(json.dumps(payload, indent=2))

    def _prune(self) -> None:
        """Remove expired instances before serving any reads."""
        now = datetime.now(timezone.utc)
        changed = False
        for name, instances in list(self._services.items()):
            active = [instance for instance in instances if instance.expires_at > now]
            if active:
                if len(active) != len(instances):
                    changed = True
                self._services[name] = active
            else:
                self._services.pop(name, None)
                changed = True
        if changed:
            self._persist()

    def register(self, registration: ServiceRegistration) -> ServiceInstance:
        self._prune()
        url = f"http://{registration.host}:{registration.port}"
        expires_at = datetime.now(timezone.utc) + timedelta(seconds=registration.ttl_seconds)

        instances = self._services.setdefault(registration.service_name, [])

        # Refresh existing instance if same url is already registered
        for idx, instance in enumerate(instances):
            if instance.url == url:
                updated = ServiceInstance(
                    service_name=registration.service_name,
                    url=url,
                    metadata=registration.metadata or instance.metadata,
                    expires_at=expires_at,
                )
                instances[idx] = updated
                self._persist()
                return updated

        new_instance = ServiceInstance(
            service_name=registration.service_name,
            url=url,
            metadata=registration.metadata,
            expires_at=expires_at,
        )
        instances.append(new_instance)
        self._persist()
        return new_instance

    def deregister(self, service_name: str, host: str, port: int) -> None:
        self._prune()
        url = f"http://{host}:{port}"
        instances = self._services.get(service_name, [])
        remaining = [instance for instance in instances if instance.url != url]
        if not remaining and service_name in self._services:
            self._services.pop(service_name, None)
        else:
            self._services[service_name] = remaining
        if len(remaining) == len(instances):
            raise HTTPException(status_code=404, detail="Service instance not found")
        self._persist()

    def discover(self, service_name: str) -> List[ServiceInstance]:
        self._prune()
        return self._services.get(service_name, [])


registry = ServiceRegistry()
app = FastAPI(title="Service Registry")


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/register", response_model=ServiceInstance)
def register_service(registration: ServiceRegistration) -> ServiceInstance:
    return registry.register(registration)


@app.post("/heartbeat", response_model=ServiceInstance)
def heartbeat(registration: ServiceRegistration) -> ServiceInstance:
    # Heartbeat is just a TTL refresh; metadata is not required on heartbeats.
    existing_meta: Optional[Dict[str, str]] = None
    for instance in registry.discover(registration.service_name):
        if instance.url == f"http://{registration.host}:{registration.port}":
            existing_meta = instance.metadata
            break
    if existing_meta is not None and not registration.metadata:
        registration.metadata = existing_meta
    return registry.register(registration)


@app.delete("/deregister")
def deregister_service(service_name: str, host: str, port: int) -> dict:
    registry.deregister(service_name=service_name, host=host, port=port)
    return {"status": "deregistered"}


@app.get("/discover/{service_name}", response_model=List[ServiceInstance])
def discover_service(service_name: str) -> List[ServiceInstance]:
    return registry.discover(service_name)


@app.get("/services", response_model=List[ServiceSummary])
def list_services() -> List[ServiceSummary]:
    """List all services with their active instances and a link to the discovery endpoint."""
    registry._prune()
    summaries: List[ServiceSummary] = []
    for name, instances in sorted(registry._services.items()):
        summaries.append(
            ServiceSummary(
                service_name=name,
                discover_url=f"/discover/{name}",
                instances=instances,
            )
        )
    return summaries
