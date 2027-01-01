"""Testes unitários do cliente HTTP da UI, formatadores Decimal e guardrail ADR-003."""

from __future__ import annotations

import ast
import json
from decimal import Decimal
from pathlib import Path

import httpx
import pytest

from src.ui.api_client import ApiError, ProvidentiaApiClient
from src.ui.formatting import badge_estado, badge_nivel, fmt_brl, fmt_num, fmt_pct, to_decimal


def test_formatadores_decimal_e_badges() -> None:
    assert to_decimal(None) is None
    assert to_decimal("") is None
    assert to_decimal("invalid") is None
    assert to_decimal("12.345600") == Decimal("12.345600")

    assert fmt_brl(None) == "—"
    assert fmt_brl("1234.565") == "R$ 1.234,57"
    assert fmt_brl("-50.1") == "-R$ 50,10"

    assert fmt_pct(None) == "—"
    assert fmt_pct("0.185000") == "18,50%"
    assert fmt_pct("-0.0525") == "-5,25%"

    assert fmt_num("1234.5", 2) == "1.234,50"
    assert fmt_num(None) == "—"

    assert "APROVADO_APORTE" in badge_estado("APROVADO_APORTE")
    assert "QUARENTENA_REVISAO" in badge_estado("QUARENTENA_REVISAO")
    assert "VERMELHO" in badge_nivel("VERMELHO")


def test_api_client_operacoes_e_erros_http() -> None:
    chamadas: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        chamadas.append((request.method, request.url.path))
        if request.method == "GET" and request.url.path == "/api/v1/ativos":
            return httpx.Response(200, json=[{"ticker": "BBAS3", "estado": "APROVADO_APORTE"}])
        if request.method == "POST" and request.url.path == "/api/v1/alocacao/simular":
            body = json.loads(request.content.decode())
            assert body["aporte_novo"] == "1500.000000"
            return httpx.Response(
                200,
                json={"valor_disponivel": "1500.000000", "destino_selic_total": False, "itens": []},
            )
        if request.method == "DELETE" and request.url.path == "/api/v1/carteira/lancamentos/9":
            return httpx.Response(204)
        if request.method == "PUT" and request.url.path == "/api/v1/configuracoes/aliquota_ir_jcp":
            return httpx.Response(
                200,
                json={"chave": "aliquota_ir_jcp", "valor_numerico": "0.150000"},
            )
        if request.method == "GET" and request.url.path == "/api/v1/ativos/XXXX3/analise":
            return httpx.Response(404, json={"detail": "Ativo 'XXXX3' não encontrado."})
        if request.method == "POST" and request.url.path == "/api/v1/ativos":
            return httpx.Response(409, json={"detail": "Registro duplicado."})
        return httpx.Response(422, json={"detail": "Payload inválido."})

    client = ProvidentiaApiClient(
        base_url="http://api.local:8000/",
        transport=httpx.MockTransport(handler),
    )

    ativos = client.listar_ativos()
    assert ativos[0]["ticker"] == "BBAS3"

    plano = client.simular_aporte({"aporte_novo": "1500.000000"})
    assert plano["valor_disponivel"] == "1500.000000"

    assert client.deletar_lancamento(9) is None

    cfg = client.atualizar_configuracao("aliquota_ir_jcp", {"valor_numerico": "0.150000"})
    assert cfg["valor_numerico"] == "0.150000"

    with pytest.raises(ApiError) as exc_404:
        client.obter_analise("XXXX3")
    assert exc_404.value.status_code == 404
    assert "XXXX3" in exc_404.value.detail

    with pytest.raises(ApiError) as exc_409:
        client.criar_ativo({"ticker": "BBAS3"})
    assert exc_409.value.status_code == 409

    with pytest.raises(ApiError) as exc_422:
        client.criar_lancamento({"tipo_evento": "APORTE_CAIXA"})
    assert exc_422.value.status_code == 422

    assert ("GET", "/api/v1/ativos") in chamadas
    assert ("DELETE", "/api/v1/carteira/lancamentos/9") in chamadas


def test_adr003_ui_nao_importa_banco_ou_repositorio() -> None:
    ui_dir = Path("src/ui")
    arquivos = sorted(ui_dir.rglob("*.py"))
    assert len(arquivos) >= 7

    for arquivo in arquivos:
        arvore = ast.parse(arquivo.read_text(encoding="utf-8"), filename=str(arquivo))
        for node in ast.walk(arvore):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith("psycopg"), arquivo
                    assert not alias.name.startswith("src.repository"), arquivo
            elif isinstance(node, ast.ImportFrom) and node.module is not None:
                assert not node.module.startswith("psycopg"), arquivo
                assert not node.module.startswith("src.repository"), arquivo
