"""Testes de contrato dos endpoints REST /api/v1/* (FastAPI TestClient)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from fastapi.testclient import TestClient

from src.api.main import app
from src.repository.ativos_repo import deletar_ativo_por_ticker
from src.repository.carteira_repo import deletar_lancamento
from src.repository.config_repo import atualizar_configuracao, listar_configuracoes


def test_endpoints_ativos_auditoria_analise_e_conflito_409() -> None:
    ticker = "TAPI3"
    deletar_ativo_por_ticker(ticker)
    try:
        with TestClient(app) as client:
            payload = {
                "ticker": ticker,
                "nome": "API Teste Seguros",
                "setor_besst": "SEGUROS",
                "tipo_acao": "ON",
                "tag_along": "1.000000",
                "peso_alvo": "0.100000",
            }
            resp_create = client.post("/api/v1/ativos", json=payload)
            assert resp_create.status_code == 201
            body = resp_create.json()
            assert body["ticker"] == ticker
            assert isinstance(body["tag_along"], str)
            assert body["estado"] == "BLOQUEADO_REVISAO"

            # Duplicado -> 409 Conflict
            resp_dup = client.post("/api/v1/ativos", json=payload)
            assert resp_dup.status_code == 409

            # Patch metadados
            resp_patch = client.patch(f"/api/v1/ativos/{ticker}", json={"peso_alvo": "0.120000"})
            assert resp_patch.status_code == 200
            assert resp_patch.json()["peso_alvo"] == "0.120000"

            # Auditoria trimestral
            resp_aud = client.post(
                f"/api/v1/ativos/{ticker}/auditorias",
                json={
                    "data_auditoria": date.today().isoformat(),
                    "tese_ativa": True,
                    "flags_quarentena": {"perda_canal_exclusivo": False},
                    "observacoes": "Release OK",
                },
            )
            assert resp_aud.status_code == 201

            resp_auds = client.get(f"/api/v1/ativos/{ticker}/auditorias")
            assert resp_auds.status_code == 200
            assert len(resp_auds.json()) == 1

            # Análise completa + persistência de snapshot
            resp_analise = client.get(f"/api/v1/ativos/{ticker}/analise?salvar_snapshot=true")
            assert resp_analise.status_code == 200
            analise = resp_analise.json()
            assert analise["ticker"] == ticker
            assert analise["qualidade"]["dias_sem_auditoria"] == 0
    finally:
        deletar_ativo_por_ticker(ticker)


def test_endpoints_proventos_calendario_carteira_alocacao_config_e_etl() -> None:
    orig_aliquota = next(
        c.valor_numerico for c in listar_configuracoes() if c.chave == "aliquota_ir_jcp"
    )
    lanc_criado_id: int | None = None
    try:
        with TestClient(app) as client:
            # Lista de ativos reais populada pelo catálogo B3 (RN-34)
            resp_ativos = client.get("/api/v1/ativos?incluir_estatais=true")
            assert resp_ativos.status_code == 200
            ativos = resp_ativos.json()
            assert len(ativos) >= 7
            tickers = {a["ticker"] for a in ativos}
            assert {"ITUB4", "BBDC4", "TAEE11", "PSSA3", "VIVT3", "TIMS3", "BBAS3"}.issubset(
                tickers
            )

            resp_privados = client.get("/api/v1/ativos?incluir_estatais=false")
            assert resp_privados.status_code == 200
            assert all(not a["eh_estatal"] for a in resp_privados.json())

            # Análise com valuation serializando Decimal como string
            resp_taee = client.get("/api/v1/ativos/TAEE11/analise")
            assert resp_taee.status_code == 200
            taee = resp_taee.json()
            assert taee["valuation"] is not None
            assert isinstance(taee["valuation"]["preco_teto"], str)
            assert isinstance(taee["valuation"]["margem_seguranca"], str)

            # Proventos e flag extraordinária
            resp_provs = client.get("/api/v1/proventos?ticker=TAEE11")
            assert resp_provs.status_code == 200
            provs = resp_provs.json()
            assert len(provs) > 0
            assert isinstance(provs[0]["valor_liquido_estimado"], str)

            # Calendário 12 meses e sugestão automática de carteira 12m (100% privada)
            resp_cal = client.get("/api/v1/calendario-dividendos")
            assert resp_cal.status_code == 200
            assert "meses_cobertos_carteira" in resp_cal.json()

            resp_sug = client.get("/api/v1/alocacao/sugestao-carteira-12m")
            assert resp_sug.status_code == 200
            sug = resp_sug.json()
            assert len(sug["itens"]) >= 1
            sug_tickers = {it["ticker"] for it in sug["itens"]}
            estatais = {a["ticker"] for a in ativos if a["eh_estatal"]}
            assert sug_tickers.isdisjoint(estatais)

            # Carteira: resumo + validação de lançamento + criação/exclusão
            resp_resumo = client.get("/api/v1/carteira/resumo")
            assert resp_resumo.status_code == 200
            resumo = resp_resumo.json()
            assert isinstance(resumo["patrimonio_total"], str)

            resp_invalido = client.post(
                "/api/v1/carteira/lancamentos",
                json={
                    "data_evento": date.today().isoformat(),
                    "tipo_evento": "APORTE_CAIXA",
                    "ticker": "ITUB4",
                    "valor_total": "100.00",
                },
            )
            assert resp_invalido.status_code == 422

            resp_lanc = client.post(
                "/api/v1/carteira/lancamentos",
                json={
                    "data_evento": date.today().isoformat(),
                    "tipo_evento": "RENDIMENTO_SELIC",
                    "valor_total": "10.00",
                    "observacao": "Teste API",
                },
            )
            assert resp_lanc.status_code == 201
            lanc_criado_id = resp_lanc.json()["id"]

            resp_del = client.delete(f"/api/v1/carteira/lancamentos/{lanc_criado_id}")
            assert resp_del.status_code == 204
            lanc_criado_id = None

            # Simulação de aporte mensal
            resp_sim = client.post(
                "/api/v1/alocacao/simular",
                json={
                    "aporte_novo": "5000.00",
                    "somar_dividendos_mes_anterior": True,
                    "usar_caixa_selic": False,
                },
            )
            assert resp_sim.status_code == 200
            plano = resp_sim.json()
            assert isinstance(plano["valor_disponivel"], str)
            assert len(plano["itens"]) <= 2

            # Atualização de configuração global (e restauração no finally)
            resp_cfg = client.put(
                "/api/v1/configuracoes/aliquota_ir_jcp",
                json={"valor_numerico": "0.150000"},
            )
            assert resp_cfg.status_code == 200
            assert resp_cfg.json()["valor_numerico"] == "0.150000"

            # Macro NTN-B e ETL
            resp_ntnb = client.get("/api/v1/macro/ntnb")
            assert resp_ntnb.status_code == 200
            assert resp_ntnb.json() is not None
            assert isinstance(resp_ntnb.json()["taxa_real_anual"], str)

            resp_etl = client.post("/api/v1/etl/executar", json={"job": "health"})
            assert resp_etl.status_code == 200
            assert resp_etl.json()["status"] == "SUCESSO"

            resp_status = client.get("/api/v1/etl/status?limit=5")
            assert resp_status.status_code == 200
            assert len(resp_status.json()) >= 1
    finally:
        if lanc_criado_id is not None:
            deletar_lancamento(lanc_criado_id)
        if orig_aliquota is not None:
            atualizar_configuracao("aliquota_ir_jcp", valor_numerico=Decimal(orig_aliquota))
