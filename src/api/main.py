"""Entrypoint FastAPI com probes Kubernetes (/healthz, /readyz), OpenAPI e routers v1."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse
from psycopg.errors import CheckViolation, UniqueViolation

from src.api.routers import alocacao, ativos, carteira, config_etl, proventos
from src.config import configure_logging
from src.repository.connection import check_database_health, close_pool, init_pool


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    configure_logging()
    init_pool()
    try:
        yield
    finally:
        close_pool()


app = FastAPI(
    title="Providentia API",
    version="0.2.0",
    description="API de análise fundamentalista BESST, Preço-Teto dinâmico e alocação mensal.",
    lifespan=lifespan,
)


@app.exception_handler(UniqueViolation)
async def unique_violation_handler(_request: Request, exc: UniqueViolation) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_409_CONFLICT,
        content={
            "detail": "Registro duplicado viola restrição de unicidade.",
            "code": exc.sqlstate,
        },
    )


@app.exception_handler(CheckViolation)
async def check_violation_handler(_request: Request, exc: CheckViolation) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={"detail": "Dados violam restrição de integridade do banco.", "code": exc.sqlstate},
    )


app.include_router(ativos.router)
app.include_router(proventos.router)
app.include_router(carteira.router)
app.include_router(alocacao.router)
app.include_router(config_etl.router)


@app.get("/healthz", tags=["Probes"])
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/readyz", tags=["Probes"])
def readyz() -> JSONResponse:
    healthy, error = check_database_health()
    if not healthy:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status": "not_ready", "database": "error", "detail": error},
        )
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content={"status": "ready", "database": "ok"},
    )
