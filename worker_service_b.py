"""
Second self-registering worker service to demonstrate multiple instances in the registry.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
from contextlib import asynccontextmanager
from typing import Optional

import httpx
from fastapi import FastAPI
from pydantic import BaseModel

REGISTRY_URL = os.getenv("REGISTRY_URL", "http://localhost:8000")
SERVICE_NAME = os.getenv("SERVICE_NAME", "worker-service-b")
SERVICE_HOST = os.getenv("SERVICE_HOST", "localhost")
SERVICE_PORT = int(os.getenv("SERVICE_PORT", "8002"))
TTL_SECONDS = int(os.getenv("TTL_SECONDS", "30"))
HEARTBEAT_INTERVAL = int(os.getenv("HEARTBEAT_INTERVAL", "20"))


@asynccontextmanager
async def lifespan(app: FastAPI):
    global client, heartbeat_task
    client = httpx.AsyncClient(base_url=REGISTRY_URL, timeout=5.0)
    await register()
    heartbeat_task = asyncio.create_task(heartbeat_loop())
    try:
        yield
    finally:
        if heartbeat_task:
            heartbeat_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await heartbeat_task
        if client:
            await deregister()
            await client.aclose()


app = FastAPI(title="Worker Service B", lifespan=lifespan)

client: Optional[httpx.AsyncClient] = None
heartbeat_task: Optional[asyncio.Task] = None


class WorkResponse(BaseModel):
    service: str
    message: str


async def register() -> None:
    assert client is not None
    payload = {
        "service_name": SERVICE_NAME,
        "host": SERVICE_HOST,
        "port": SERVICE_PORT,
        "ttl_seconds": TTL_SECONDS,
        "metadata": {"team": "example", "env": "local", "variant": "b"},
    }
    await client.post("/register", json=payload)


async def heartbeat_loop() -> None:
    assert client is not None
    while True:
        await asyncio.sleep(HEARTBEAT_INTERVAL)
        await client.post(
            "/heartbeat",
            json={
                "service_name": SERVICE_NAME,
                "host": SERVICE_HOST,
                "port": SERVICE_PORT,
                "ttl_seconds": TTL_SECONDS,
            },
        )


async def deregister() -> None:
    assert client is not None
    await client.delete(
        "/deregister",
        params={"service_name": SERVICE_NAME, "host": SERVICE_HOST, "port": SERVICE_PORT},
    )


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}


@app.get("/work", response_model=WorkResponse)
async def do_work() -> WorkResponse:
    return WorkResponse(service=SERVICE_NAME, message="Hello from worker service B!")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("worker_service_b:app", host="0.0.0.0", port=SERVICE_PORT, reload=True)
