"""Testes unitários do Estágio 3 — Calendário 12 Meses e Alocador Mensal (RN-27..33)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from src.domain.alocador import (
    calcular_cobertura,
    identificar_meses_descobertos,
    mapear_meses_habituais,
    simular_aporte,
)
from src.domain.models import (
    AvaliacaoAtivo,
    EstadoAtivo,
    ParametrosGlobais,
    PosicaoCarteira,
    ProventoEvento,
    ResultadoQualidade,
    ResultadoValuation,
    SetorBESST,
    TipoProvento,
)

PARAMS = ParametrosGlobais()


def _avaliacao_fake(
    ticker: str,
    setor: SetorBESST,
    estado: EstadoAtivo,
    preco_atual: Decimal,
    preco_teto: Decimal,
) -> AvaliacaoAtivo:
    ms = (preco_teto - preco_atual) / preco_teto if preco_teto > 0 else Decimal("-1")
    return AvaliacaoAtivo(
        ticker=ticker,
        setor_besst=setor,
        estado=estado,
        qualidade=ResultadoQualidade(
            elegivel_camada1=True,
            sinal_verde_setor=True,
            quarentena=estado == EstadoAtivo.QUARENTENA_REVISAO,
            bloqueado_revisao=estado == EstadoAtivo.BLOQUEADO_REVISAO,
            dados_ausentes=False,
            dias_sem_auditoria=10,
            motivos=(),
        ),
        valuation=ResultadoValuation(
            dpa_base=Decimal("2.00"),
            dpa_proj=Decimal("2.00"),
            yield_alvo=Decimal("0.08"),
            preco_teto=preco_teto,
            preco_atual=preco_atual,
            margem_seguranca=ms,
            q1=Decimal("2.00"),
            q3=Decimal("2.00"),
            limite_superior_iqr=Decimal("2.00"),
            trava_lpa_aplicada=False,
            serie_anual=(),
        ),
        motivos=(),
    )


def test_rn30_e_rn31_calendario_por_data_pagamento_2_de_3_anos() -> None:
    proventos = (
        # Mês 3 pago em 2023 e 2025 (data_com foi em fev, mas pagamento em mar -> conta mês 3!)
        ProventoEvento(
            TipoProvento.DIVIDENDO, date(2023, 2, 20), date(2023, 3, 5), Decimal("1.00")
        ),
        ProventoEvento(
            TipoProvento.DIVIDENDO, date(2025, 2, 20), date(2025, 3, 5), Decimal("1.00")
        ),
        # Mês 6 pago só em 1 ano -> NÃO é habitual
        ProventoEvento(
            TipoProvento.DIVIDENDO, date(2024, 6, 1), date(2024, 6, 15), Decimal("1.00")
        ),
        # Mês 9 pago em 2 anos, mas um deles extraordinário -> NÃO é habitual
        ProventoEvento(
            TipoProvento.DIVIDENDO, date(2023, 9, 1), date(2023, 9, 15), Decimal("1.00")
        ),
        ProventoEvento(
            TipoProvento.DIVIDENDO,
            date(2024, 9, 1),
            date(2024, 9, 15),
            Decimal("3.00"),
            eh_extraordinario=True,
        ),
        # Ano fora da janela de 3 anos fechados (2022) -> ignorado para ano_ref=2026
        ProventoEvento(
            TipoProvento.DIVIDENDO, date(2022, 6, 1), date(2022, 6, 15), Decimal("1.00")
        ),
    )
    assert mapear_meses_habituais(proventos, ano_ref=2026) == (3,)


def test_rn28_sem_ativo_aprovado_direciona_100_por_cento_selic() -> None:
    avaliacoes = (
        _avaliacao_fake(
            "ITUB4", SetorBESST.BANCOS, EstadoAtivo.AGUARDAR_PRECO, Decimal("35"), Decimal("30")
        ),
        _avaliacao_fake(
            "TAEE11",
            SetorBESST.ENERGIA,
            EstadoAtivo.BLOQUEADO_REVISAO,
            Decimal("30"),
            Decimal("35"),
        ),
    )
    plano = simular_aporte(
        valor_disponivel=Decimal("5000.00"),
        avaliacoes=avaliacoes,
        posicoes=(),
        pesos_alvo={"ITUB4": Decimal("0.15"), "TAEE11": Decimal("0.15")},
        meses_habituais_por_ticker={},
        params=PARAMS,
    )
    assert plano.destino_selic_total is True
    assert plano.itens == ()
    assert plano.valor_em_acoes == Decimal("0")
    assert plano.valor_caixa_selic == Decimal("5000.000000")


def test_rn32_e_rn33_formula_score_cobertura_e_maximo_2_ativos() -> None:
    # Carteira já cobre 10 meses (1..10); meses descobertos = (11, 12)
    posicoes = (
        PosicaoCarteira(
            "ITUB4", SetorBESST.BANCOS, Decimal("1000"), Decimal("30.00"), Decimal("0.15")
        ),
        PosicaoCarteira(
            "VIVT3", SetorBESST.TELECOM, Decimal("1000"), Decimal("50.00"), Decimal("0.15")
        ),
        PosicaoCarteira(
            "SAPR11", SetorBESST.SANEAMENTO, Decimal("1000"), Decimal("20.00"), Decimal("0.15")
        ),
    )
    # 3 candidatos aprovados com mesma MS (30% -> ms_norm=1) e mesmo Gap (15% -> gap_norm=1):
    # TAEE11 cobre ambos meses descobertos (cobertura = 1.0 -> score 1.30)
    # CXSE3 cobre 1 mês descoberto (cobertura = 0.5 -> score 1.15)
    # BBAS3 cobre 0 meses descobertos (cobertura = 0.0 -> score 1.00) -> fora (RN-33: max 2)
    avaliacoes = (
        _avaliacao_fake(
            "BBAS3", SetorBESST.BANCOS, EstadoAtivo.APROVADO_APORTE, Decimal("21.00"), Decimal("30")
        ),
        _avaliacao_fake(
            "TAEE11",
            SetorBESST.ENERGIA,
            EstadoAtivo.APROVADO_APORTE,
            Decimal("28.00"),
            Decimal("40"),
        ),
        _avaliacao_fake(
            "CXSE3",
            SetorBESST.SEGUROS,
            EstadoAtivo.APROVADO_APORTE,
            Decimal("14.00"),
            Decimal("20"),
        ),
    )
    meses = {
        "ITUB4": tuple(range(1, 11)),
        "VIVT3": (4, 8),
        "SAPR11": (6,),
        "TAEE11": (5, 11, 12),
        "CXSE3": (5, 11),
        "BBAS3": (3, 6, 9),
    }
    assert identificar_meses_descobertos(posicoes, meses) == (11, 12)
    assert calcular_cobertura(meses["TAEE11"], (11, 12)) == Decimal("1.000000")
    assert calcular_cobertura(meses["CXSE3"], (11, 12)) == Decimal("0.500000")

    plano = simular_aporte(
        valor_disponivel=Decimal("4900.00"),
        avaliacoes=avaliacoes,
        posicoes=posicoes,
        pesos_alvo={"TAEE11": Decimal("0.15"), "CXSE3": Decimal("0.15"), "BBAS3": Decimal("0.15")},
        meses_habituais_por_ticker=meses,
        params=PARAMS,
    )
    assert plano.destino_selic_total is False
    assert [it.ticker for it in plano.itens] == ["TAEE11", "CXSE3"]
    assert plano.scores[0].score == Decimal("1.300000")
    assert plano.scores[1].score == Decimal("1.150000")
    assert plano.scores[2].score == Decimal("1.000000")
    assert plano.valor_em_acoes + plano.valor_caixa_selic == Decimal("4900.000000")


def test_rn27_teto_20_por_ativo_e_35_por_setor_com_rateio_proporcional() -> None:
    # Patrimônio atual = R$ 90.000; aporte = R$ 10.000 -> pós-aporte = R$ 100.000
    # Teto por ativo = R$ 20.000; teto por setor = R$ 35.000
    # BANCOS já tem R$ 31.000 (ITUB4=18.000 + BBAS3=13.000) -> folga do setor = R$ 4.000
    # BBAS3 tem maior gap para 20%, logo recebe mais que ITUB4; ambos respeitam teto 20% e 35%
    posicoes = (
        PosicaoCarteira(
            "ITUB4", SetorBESST.BANCOS, Decimal("900"), Decimal("20.00"), Decimal("0.20")
        ),
        PosicaoCarteira(
            "BBAS3", SetorBESST.BANCOS, Decimal("650"), Decimal("20.00"), Decimal("0.20")
        ),
        PosicaoCarteira(
            "TAEE11", SetorBESST.ENERGIA, Decimal("1000"), Decimal("25.00"), Decimal("0.20")
        ),
        PosicaoCarteira(
            "VIVT3", SetorBESST.TELECOM, Decimal("850"), Decimal("40.00"), Decimal("0.20")
        ),
    )
    avaliacoes = (
        _avaliacao_fake(
            "ITUB4", SetorBESST.BANCOS, EstadoAtivo.APROVADO_APORTE, Decimal("20.00"), Decimal("30")
        ),
        _avaliacao_fake(
            "BBAS3", SetorBESST.BANCOS, EstadoAtivo.APROVADO_APORTE, Decimal("20.00"), Decimal("30")
        ),
    )
    plano = simular_aporte(
        valor_disponivel=Decimal("10000.00"),
        avaliacoes=avaliacoes,
        posicoes=posicoes,
        pesos_alvo={"ITUB4": Decimal("0.20"), "BBAS3": Decimal("0.20")},
        meses_habituais_por_ticker={},
        params=PARAMS,
    )
    assert plano.destino_selic_total is False
    alocacoes = {it.ticker: it for it in plano.itens}
    assert alocacoes["BBAS3"].valor_alocado > alocacoes["ITUB4"].valor_alocado
    assert alocacoes["ITUB4"].valor_alocado <= Decimal("2000.000000")
    assert plano.valor_em_acoes <= Decimal("4000.000000")
    assert plano.valor_em_acoes == Decimal("3980.000000")
    assert plano.valor_caixa_selic == Decimal("6020.000000")
    assert all(it.limitado_por_teto for it in plano.itens)


def test_rn27_rateio_igualitario_no_mesmo_setor_com_scores_identicos() -> None:
    # BANCOS tem R$ 31.000 (15.500 cada) -> folga do setor = R$ 4.000 -> 2.000 cada (100 ações)
    posicoes = (
        PosicaoCarteira(
            "ITUB4", SetorBESST.BANCOS, Decimal("775"), Decimal("20.00"), Decimal("0.20")
        ),
        PosicaoCarteira(
            "BBAS3", SetorBESST.BANCOS, Decimal("775"), Decimal("20.00"), Decimal("0.20")
        ),
        PosicaoCarteira(
            "TAEE11", SetorBESST.ENERGIA, Decimal("1000"), Decimal("25.00"), Decimal("0.20")
        ),
        PosicaoCarteira(
            "VIVT3", SetorBESST.TELECOM, Decimal("850"), Decimal("40.00"), Decimal("0.20")
        ),
    )
    avaliacoes = (
        _avaliacao_fake(
            "ITUB4", SetorBESST.BANCOS, EstadoAtivo.APROVADO_APORTE, Decimal("20.00"), Decimal("30")
        ),
        _avaliacao_fake(
            "BBAS3", SetorBESST.BANCOS, EstadoAtivo.APROVADO_APORTE, Decimal("20.00"), Decimal("30")
        ),
    )
    plano = simular_aporte(
        valor_disponivel=Decimal("10000.00"),
        avaliacoes=avaliacoes,
        posicoes=posicoes,
        pesos_alvo={"ITUB4": Decimal("0.20"), "BBAS3": Decimal("0.20")},
        meses_habituais_por_ticker={},
        params=PARAMS,
    )
    alocacoes = {it.ticker: it for it in plano.itens}
    assert alocacoes["ITUB4"].quantidade_comprar == 100
    assert alocacoes["BBAS3"].quantidade_comprar == 100
    assert plano.valor_em_acoes == Decimal("4000.000000")
    assert plano.valor_caixa_selic == Decimal("6000.000000")
