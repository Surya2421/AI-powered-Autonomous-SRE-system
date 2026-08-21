from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.routes import (
    agents,
    approvals,
    code_intelligence,
    dashboard,
    diagnosis,
    events,
    execution,
    health,
    incidents,
    policy,
    recovery,
    resolution,
    verification,
)
from services import get_settings


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    yield


settings = get_settings()
app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    description="Typed, fail-closed skeleton for an autonomous SRE system.",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(health.router)
app.include_router(incidents.router, prefix=settings.api_prefix)
app.include_router(agents.router, prefix=settings.api_prefix)
app.include_router(code_intelligence.router, prefix=settings.api_prefix)
app.include_router(diagnosis.router, prefix=settings.api_prefix)
app.include_router(resolution.router, prefix=settings.api_prefix)
app.include_router(policy.router, prefix=settings.api_prefix)
app.include_router(approvals.router, prefix=settings.api_prefix)
app.include_router(approvals.incident_router, prefix=settings.api_prefix)
app.include_router(execution.router, prefix=settings.api_prefix)
app.include_router(verification.router, prefix=settings.api_prefix)
app.include_router(recovery.router, prefix=settings.api_prefix)
app.include_router(events.router, prefix=settings.api_prefix)
app.include_router(dashboard.router, prefix=settings.api_prefix)
