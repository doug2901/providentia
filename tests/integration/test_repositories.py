"""Testes de integração dos repositórios SQL puros (psycopg v3) contra PostgreSQL 16."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from src.domain.models import IndicadorTrimestral, SetorBESST, TendenciaPDD, TipoAcao, TipoProvento
from src.repository.ativos_repo import (
    carregar_ativo_dados,
    criar_ativo,
    deletar_ativo_por_ticker,
    listar_auditorias,
    obter_ativo_por_ticker,
    obter_ultima_cotacao,
    registrar_auditoria,
    upsert_balanco_anual,
    upsert_cotacao,
    upsert_indicador_trimestral,
)
from src.repository.carteira_repo import (
    TipoEventoCarteira,
    calcular_dividendos_mes_anterior,
    calcular_posicoes_atuais,
    calcular_saldo_caixa_selic,
    criar_lancamento,
    deletar_lancamento,
)
from src.repository.config_repo import obter_ultima_ntnb, upsert_ntnb
from src.repository.connection import get_connection
from src.repository.etl_repo import finalizar_etl, listar_execucoes_etl, registrar_inicio_etl
from src.repository.proventos_repo import atualizar_extraordinario, upsert_provento


def test_crud_ativo_cotacao_indicador_override_e_provento_manual() -> None:
    ticker = "TSTR3"
    deletar_ativo_por_ticker(ticker)
    try:
        ativo = criar_ativo(
            ticker=ticker,
            nome="Ativo Teste Integracao",
            setor_besst=SetorBESST.BANCOS,
            tipo_acao=TipoAcao.ON,
            tag_along=Decimal("1.000000"),
            peso_alvo=Decimal("0.100000"),
        )
        assert obter_ativo_por_ticker(ticker) is not None

        upsert_cotacao(
            ativo_id=ativo.id,
            data_pregao=date(2026, 6, 15),
            preco_fechamento=Decimal("25.500000"),
            adtv_21d=Decimal("10000000.000000"),
            fonte="teste",
        )
        cot = obter_ultima_cotacao(ativo.id)
        assert cot is not None
        assert cot.preco_fechamento == Decimal("25.500000")

        upsert_balanco_anual(
            ativo_id=ativo.id,
            ano_fiscal=2025,
            lucro_liquido_recorrente=Decimal("1000000.000000"),
            lpa_recorrente=Decimal("2.500000"),
            proventos_brutos_totais=None,
            acoes_totais=None,
            fonte="cvm",
        )

        # Merge de fonte_map JSONB em dois upserts no mesmo trimestre
        upsert_indicador_trimestral(
            ativo_id=ativo.id,
            indicador=IndicadorTrimestral(
                ano=2026,
                trimestre=1,
                lpa_12m=Decimal("3.000000"),
                roe=Decimal("0.160000"),
                p_vp=Decimal("1.100000"),
            ),
            data_referencia=date(2026, 3, 31),
            fonte_map={"roe": "cvm", "p_vp": "brapi"},
        )
        upsert_indicador_trimestral(
            ativo_id=ativo.id,
            indicador=IndicadorTrimestral(
                ano=2026,
                trimestre=1,
                indice_basileia=Decimal("0.145000"),
                pdd_tendencia=TendenciaPDD.ESTAVEL,
            ),
            data_referencia=date(2026, 3, 31),
            fonte_map={"indice_basileia": "bcb_ifdata"},
        )
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT fonte_map FROM indicador_trimestral WHERE ativo_id = %(id)s",
                {"id": ativo.id},
            )
            fmap_row = cur.fetchone()
        assert fmap_row is not None
        assert fmap_row["fonte_map"] == {
            "roe": "cvm",
            "p_vp": "brapi",
            "indice_basileia": "bcb_ifdata",
        }

        # Auditoria com override_metricas deve prevalecer no carregar_ativo_dados
        aud = registrar_auditoria(
            ativo_id=ativo.id,
            data_auditoria=date(2026, 6, 10),
            tese_ativa=True,
            flags_quarentena={"salto_abrupto_inadimplencia": False},
            override_metricas={"indice_basileia": "0.152000"},
            observacoes="Revisão de teste",
        )
        assert aud.id > 0
        assert len(listar_auditorias(ativo.id)) == 1

        ativo_atualizado = obter_ativo_por_ticker(ticker)
        assert ativo_atualizado is not None
        assert ativo_atualizado.data_ultima_auditoria_manual == date(2026, 6, 10)

        dados = carregar_ativo_dados(ativo_atualizado, em_carteira=False)
        assert dados.indicadores_trimestrais[0].indice_basileia == Decimal("0.152000")

        # Upsert de provento protege editado_manualmente = TRUE (RN-08)
        prov = upsert_provento(
            ativo_id=ativo.id,
            tipo=TipoProvento.DIVIDENDO,
            data_com=date(2025, 5, 1),
            data_pagamento=date(2025, 5, 15),
            valor_bruto_ajustado=Decimal("1.500000"),
            fonte="brapi",
            eh_extraordinario=False,
        )
        prov_manual = atualizar_extraordinario(
            provento_id=prov.id,
            eh_extraordinario=True,
            motivo_extraordinario="Venda de subsidiária",
        )
        assert prov_manual is not None
        assert prov_manual.editado_manualmente is True

        prov_pos_etl = upsert_provento(
            ativo_id=ativo.id,
            tipo=TipoProvento.DIVIDENDO,
            data_com=date(2025, 5, 1),
            data_pagamento=date(2025, 5, 15),
            valor_bruto_ajustado=Decimal("1.600000"),
            fonte="brapi",
            eh_extraordinario=False,
            motivo_extraordinario=None,
        )
        assert prov_pos_etl.valor_bruto_ajustado == Decimal("1.600000")
        assert prov_pos_etl.eh_extraordinario is True
        assert prov_pos_etl.motivo_extraordinario == "Venda de subsidiária"
    finally:
        deletar_ativo_por_ticker(ticker)


def test_livro_lancamentos_derivacao_posicao_caixa_e_dividendos_mes_anterior() -> None:
    ticker = "TSTR4"
    deletar_ativo_por_ticker(ticker)
    lanc_ids: list[int] = []
    try:
        saldo_base = calcular_saldo_caixa_selic()
        ativo = criar_ativo(
            ticker=ticker,
            nome="Ativo Teste Carteira",
            setor_besst=SetorBESST.ENERGIA,
            tipo_acao=TipoAcao.PN,
            tag_along=Decimal("0.800000"),
            peso_alvo=Decimal("0.100000"),
        )
        upsert_cotacao(
            ativo_id=ativo.id,
            data_pregao=date(2026, 6, 15),
            preco_fechamento=Decimal("10.000000"),
            adtv_21d=Decimal("10000000.000000"),
            fonte="teste",
        )

        # Usa uma data isolada no passado distante para não colidir com dividendos do seed
        data_ref_iso = date(2005, 6, 15)
        l1 = criar_lancamento(
            data_evento=date(2005, 1, 10),
            tipo_evento=TipoEventoCarteira.APORTE_CAIXA,
            valor_total=Decimal("5000.000000"),
        )
        l2 = criar_lancamento(
            data_evento=date(2005, 2, 10),
            tipo_evento=TipoEventoCarteira.COMPRA,
            ativo_id=ativo.id,
            quantidade=Decimal("100"),
            preco_unitario=Decimal("20.000000"),
            valor_total=Decimal("2000.000000"),
        )
        l3 = criar_lancamento(
            data_evento=date(2005, 3, 10),
            tipo_evento=TipoEventoCarteira.BONIFICACAO,
            ativo_id=ativo.id,
            quantidade=Decimal("10"),
        )
        l4 = criar_lancamento(
            data_evento=date(2005, 4, 10),
            tipo_evento=TipoEventoCarteira.DESDOBRAMENTO,
            ativo_id=ativo.id,
            fator_evento=Decimal("2"),
        )
        l5 = criar_lancamento(
            data_evento=date(2005, 5, 20),
            tipo_evento=TipoEventoCarteira.PROVENTO_CREDITADO,
            ativo_id=ativo.id,
            valor_total=Decimal("350.000000"),
        )
        lanc_ids.extend([l1.id, l2.id, l3.id, l4.id, l5.id])

        posicoes = {p.ticker: p for p in calcular_posicoes_atuais()}
        # (100 compra + 10 bonificação) * 2 desdobramento = 220 ações
        assert posicoes[ticker].quantidade == Decimal("220.000000")
        assert posicoes[ticker].valor_atual == Decimal("2200.000000")

        # Delta no caixa: +5000 aporte - 2000 compra + 350 provento = +3350
        assert calcular_saldo_caixa_selic() - saldo_base == Decimal("3350.000000")
        assert calcular_dividendos_mes_anterior(data_ref_iso) == Decimal("350.000000")
    finally:
        for lid in lanc_ids:
            deletar_lancamento(lid)
        deletar_ativo_por_ticker(ticker)


def test_ntnb_e_log_etl() -> None:
    macro_orig = obter_ultima_ntnb()
    data_teste = date(2005, 1, 2)
    exec_id = registrar_inicio_etl(job_nome="test_job", fonte="pytest")
    try:
        upsert_ntnb(
            data_referencia=data_teste,
            titulo="Tesouro IPCA+ Teste",
            taxa_real_anual=Decimal("0.061234"),
            fonte="pytest",
        )
        finalizar_etl(exec_id, status="SUCESSO", registros_afetados=1)
        execs = {e.id: e for e in listar_execucoes_etl(limit=20)}
        assert execs[exec_id].status == "SUCESSO"
        assert execs[exec_id].registros_afetados == 1
        if macro_orig is None:
            atual = obter_ultima_ntnb()
            assert atual is not None
            assert atual.taxa_real_anual == Decimal("0.061234")
    finally:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM macro_ntnb_diaria WHERE data_referencia = %s", (data_teste,))
            cur.execute("DELETE FROM etl_execucao WHERE id = %s", (exec_id,))
            conn.commit()
