"""Testes de integração do bootstrap containerizado (Postgres + Flyway + psycopg v3 + FastAPI)."""

from __future__ import annotations

from decimal import Decimal

from fastapi.testclient import TestClient

from src.api.main import app
from src.repository.config_repo import listar_configuracoes


def test_flyway_seed_configuracoes_via_psycopg() -> None:
    configs = {c.chave: c for c in listar_configuracoes()}

    expected_keys = {
        "aliquota_ir_jcp",
        "yield_piso_barsi",
        "spread_risco_equity",
        "adtv_minimo",
        "tag_along_minimo",
        "dias_max_auditoria",
        "peso_max_ativo",
        "peso_max_setor",
        "max_ativos_aporte_mes",
        "piso_mensal_dividendos",
    }
    assert expected_keys.issubset(configs.keys())
    assert configs["aliquota_ir_jcp"].valor_numerico == Decimal("0.175000")
    assert configs["adtv_minimo"].valor_numerico == Decimal("5000000.000000")
    assert isinstance(configs["yield_piso_barsi"].valor_numerico, Decimal)


def test_api_probes_e_configuracoes_serializa_decimal_como_string() -> None:
    with TestClient(app) as client:
        health = client.get("/healthz")
        assert health.status_code == 200
        assert health.json() == {"status": "ok"}

        ready = client.get("/readyz")
        assert ready.status_code == 200
        assert ready.json() == {"status": "ready", "database": "ok"}

        resp = client.get("/api/v1/configuracoes")
        assert resp.status_code == 200
        payload = {item["chave"]: item for item in resp.json()}
        assert payload["aliquota_ir_jcp"]["valor_numerico"] == "0.175000"
        assert isinstance(payload["aliquota_ir_jcp"]["valor_numerico"], str)
