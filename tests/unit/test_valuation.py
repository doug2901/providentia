"""Testes unitários do Estágio 2 — Valuation, Filtros Anti-Extraordinários e Estados."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal

from src.domain.models import (
    AtivoDados,
    BalancoAnual,
    EstadoAtivo,
    FlagsQuarentena,
    IndicadorTrimestral,
    ParametrosGlobais,
    ProventoEvento,
    SetorBESST,
    TendenciaPDD,
    TipoAcao,
    TipoProvento,
)
from src.domain.valuation import avaliar_ativo, calcular_valuation, normalizar_provento_liquido

DATA_REF = date(2026, 6, 15)
PARAMS = ParametrosGlobais()


def _ativo_para_valuation(
    proventos: tuple[ProventoEvento, ...],
    balancos: tuple[BalancoAnual, ...] | None = None,
    lpa_12m: Decimal = Decimal("5.00"),
    preco_atual: Decimal = Decimal("20.00"),
) -> AtivoDados:
    if balancos is None:
        balancos = tuple(
            BalancoAnual(
                ano_fiscal=ano,
                lucro_liquido_recorrente=Decimal("1000000000"),
                lpa_recorrente=Decimal("5.00"),
            )
            for ano in range(2016, 2026)
        )
    return AtivoDados(
        ticker="ITUB4",
        nome="Itaú Unibanco",
        setor_besst=SetorBESST.BANCOS,
        tipo_acao=TipoAcao.PN,
        tag_along=Decimal("0.80"),
        peso_alvo=Decimal("0.15"),
        data_ultima_auditoria_manual=date(2026, 5, 1),
        preco_atual=preco_atual,
        adtv_21d=Decimal("500000000"),
        balancos_anuais=balancos,
        indicadores_trimestrais=(
            IndicadorTrimestral(
                ano=2026,
                trimestre=1,
                lpa_12m=lpa_12m,
                roe=Decimal("0.21"),
                indice_basileia=Decimal("0.15"),
                p_vp=Decimal("1.40"),
                pdd_tendencia=TendenciaPDD.ESTAVEL,
            ),
        ),
        proventos=proventos,
    )


def test_rn06_normalizacao_liquida_jcp_parametrizavel() -> None:
    assert normalizar_provento_liquido(
        Decimal("2.00"), TipoProvento.DIVIDENDO, Decimal("0.175")
    ) == Decimal("2.000000")
    assert normalizar_provento_liquido(
        Decimal("2.00"), TipoProvento.JCP, Decimal("0.175")
    ) == Decimal("1.650000")
    assert normalizar_provento_liquido(
        Decimal("2.00"), TipoProvento.JCP, Decimal("0.150")
    ) == Decimal("1.700000")


def test_rn08_e_rn11_descarta_extraordinario_e_ano_corrente() -> None:
    proventos = tuple(
        ProventoEvento(
            tipo=TipoProvento.DIVIDENDO,
            data_com=date(ano, 4, 1),
            data_pagamento=date(ano, 4, 15),
            valor_bruto_ajustado=Decimal("2.00"),
        )
        for ano in range(2021, 2026)
    ) + (
        # Extraordinário dentro da janela -> ignorado (RN-08)
        ProventoEvento(
            tipo=TipoProvento.DIVIDENDO,
            data_com=date(2025, 8, 1),
            data_pagamento=date(2025, 8, 15),
            valor_bruto_ajustado=Decimal("10.00"),
            eh_extraordinario=True,
        ),
        # Ano corrente incompleto (2026) -> ignorado (RN-11)
        ProventoEvento(
            tipo=TipoProvento.DIVIDENDO,
            data_com=date(2026, 2, 1),
            data_pagamento=date(2026, 2, 15),
            valor_bruto_ajustado=Decimal("9.00"),
        ),
    )

    val = calcular_valuation(_ativo_para_valuation(proventos), Decimal("0.06"), PARAMS, DATA_REF)
    assert val is not None
    assert val.dpa_base == Decimal("2.000000")
    assert val.dpa_proj == Decimal("2.000000")
    assert val.yield_alvo == Decimal("0.070000")  # max(6%, 6% + 1%)
    assert val.preco_teto == Decimal("28.571429")
    assert val.margem_seguranca == Decimal("0.300000")  # (28.571429 - 20) / 28.571429


def test_rn09_corte_payout_110_por_cento_e_prejuizo() -> None:
    balancos = tuple(
        BalancoAnual(
            ano_fiscal=ano,
            lucro_liquido_recorrente=Decimal("1000000000"),
            # Em 2025 LPA foi 1.00 -> teto bruto = 1.10; em 2021 LPA <= 0 -> zera provento
            lpa_recorrente=(
                Decimal("-1.00")
                if ano == 2021
                else Decimal("1.00")
                if ano == 2025
                else Decimal("5.00")
            ),
        )
        for ano in range(2016, 2026)
    )
    proventos = (
        ProventoEvento(
            TipoProvento.DIVIDENDO, date(2021, 5, 1), date(2021, 5, 10), Decimal("2.00")
        ),
        ProventoEvento(
            TipoProvento.DIVIDENDO, date(2022, 5, 1), date(2022, 5, 10), Decimal("2.00")
        ),
        ProventoEvento(
            TipoProvento.DIVIDENDO, date(2023, 5, 1), date(2023, 5, 10), Decimal("2.00")
        ),
        ProventoEvento(
            TipoProvento.DIVIDENDO, date(2024, 5, 1), date(2024, 5, 10), Decimal("2.00")
        ),
        ProventoEvento(
            TipoProvento.JCP, date(2025, 5, 1), date(2025, 5, 10), Decimal("2.20")
        ),
    )
    val = calcular_valuation(
        _ativo_para_valuation(proventos, balancos=balancos),
        Decimal("0.04"),
        PARAMS,
        DATA_REF,
    )
    assert val is not None
    detalhes = {d.ano: d for d in val.serie_anual}
    assert detalhes[2021].cortado_payout is True
    assert detalhes[2021].liquido_pos_payout == Decimal("0")
    # 2025: bruto 2.20, teto 1.10 (fator 0.5). JCP liq = 1.815 -> pós-corte = 0.9075
    assert detalhes[2025].cortado_payout is True
    assert detalhes[2025].liquido_pos_payout == Decimal("0.907500")


def test_rn10_filtro_iqr_e_rn12_media_ponderada() -> None:
    # Série anual: [1.00, 1.10, 1.20, 1.30, 5.00]
    # Ordenada: Q1 = 1.10, Q3 = 1.30, IQR = 0.20, limite_sup = 1.30 + 1.5 * 0.20 = 1.60
    # 2025 (5.00) é cortado para 1.60!
    valores = [Decimal("1.00"), Decimal("1.10"), Decimal("1.20"), Decimal("1.30"), Decimal("5.00")]
    proventos = tuple(
        ProventoEvento(
            tipo=TipoProvento.DIVIDENDO,
            data_com=date(2021 + i, 5, 1),
            data_pagamento=date(2021 + i, 5, 15),
            valor_bruto_ajustado=v,
        )
        for i, v in enumerate(valores)
    )
    balancos = tuple(
        BalancoAnual(
            ano_fiscal=ano,
            lucro_liquido_recorrente=Decimal("1000000000"),
            lpa_recorrente=Decimal("10.00"),  # Não corta via payout, apenas via IQR
        )
        for ano in range(2016, 2026)
    )
    val = calcular_valuation(
        _ativo_para_valuation(proventos, balancos=balancos, lpa_12m=Decimal("10.00")),
        Decimal("0.03"),  # 3% + 2% = 5% < piso 6% -> Yield Alvo = 6% (RN-14)
        PARAMS,
        DATA_REF,
    )
    assert val is not None
    assert val.q1 == Decimal("1.100000")
    assert val.q3 == Decimal("1.300000")
    assert val.limite_superior_iqr == Decimal("1.600000")
    assert val.serie_anual[-1].cortado_iqr is True
    assert val.serie_anual[-1].liquido_pos_iqr == Decimal("1.600000")

    # Média ponderada: (1*1.00 + 2*1.10 + 3*1.20 + 4*1.30 + 5*1.60) / 15 = 20.00 / 15 = 1.333333
    assert val.dpa_base == Decimal("1.333333")
    assert val.yield_alvo == Decimal("0.060000")  # Piso Barsi (RN-14)
    assert val.preco_teto == Decimal("22.222217")


def test_rn13_trava_lpa_12m_e_rn29_aguardar_preco() -> None:
    # Histórico paga 3.00/ano, mas LPA 12m caiu para 1.00 -> trava corta DPA_proj para 1.10
    proventos = tuple(
        ProventoEvento(
            tipo=TipoProvento.DIVIDENDO,
            data_com=date(ano, 5, 1),
            data_pagamento=date(ano, 5, 15),
            valor_bruto_ajustado=Decimal("3.00"),
        )
        for ano in range(2021, 2026)
    )
    ativo = _ativo_para_valuation(proventos, lpa_12m=Decimal("1.00"), preco_atual=Decimal("20.00"))
    av = avaliar_ativo(ativo, Decimal("0.06"), PARAMS, DATA_REF)
    assert av.valuation is not None
    assert av.valuation.trava_lpa_aplicada is True
    assert av.valuation.dpa_proj == Decimal("1.100000")
    # Preço-teto = 1.10 / 0.07 = 15.714286 < preço atual 20.00 -> AGUARDAR_PRECO (não Quarentena!)
    assert av.valuation.preco_teto == Decimal("15.714286")
    assert av.estado == EstadoAtivo.AGUARDAR_PRECO


def test_maquina_4_estados_precedencia_quarentena_sobre_revisao() -> None:
    proventos = tuple(
        ProventoEvento(
            tipo=TipoProvento.DIVIDENDO,
            data_com=date(ano, 5, 1),
            data_pagamento=date(ano, 5, 15),
            valor_bruto_ajustado=Decimal("2.00"),
        )
        for ano in range(2021, 2026)
    )
    # Aprovado para aporte (P_atual=20 <= P_teto=28.571429)
    ativo_ok = _ativo_para_valuation(proventos, preco_atual=Decimal("20.00"))
    assert avaliar_ativo(ativo_ok, Decimal("0.06"), PARAMS, DATA_REF).estado == (
        EstadoAtivo.APROVADO_APORTE
    )

    # Quarentena vence mesmo quando revisão também está vencida (> 100 dias)
    ativo_quarentena_e_vencido = replace(
        ativo_ok,
        data_ultima_auditoria_manual=date(2025, 1, 1),
        flags_quarentena=FlagsQuarentena(salto_abrupto_inadimplencia=True),
    )
    assert avaliar_ativo(ativo_quarentena_e_vencido, Decimal("0.06"), PARAMS, DATA_REF).estado == (
        EstadoAtivo.QUARENTENA_REVISAO
    )


def test_rn14_yield_alvo_teto_maximo_ntnb_alta() -> None:
    proventos = tuple(
        ProventoEvento(
            tipo=TipoProvento.DIVIDENDO,
            data_com=date(ano, 5, 1),
            data_pagamento=date(ano, 5, 15),
            valor_bruto_ajustado=Decimal("2.00"),
        )
        for ano in range(2021, 2026)
    )
    # NTN-B 7,35% + spread 1,0% = 8,35% -> limitado ao teto calibrado de 8,0%
    val = calcular_valuation(
        _ativo_para_valuation(proventos, preco_atual=Decimal("20.00")),
        Decimal("0.0735"),
        PARAMS,
        DATA_REF,
    )
    assert val is not None
    assert val.yield_alvo == Decimal("0.080000")
    assert val.preco_teto == Decimal("25.000000")
