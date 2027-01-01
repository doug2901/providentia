"""Testes unitários do Estágio 1 — Camada 1, Strategy BESST (RN-01..05, RN-16..26)."""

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
    NivelAlerta,
    ParametrosGlobais,
    ProventoEvento,
    SetorBESST,
    SubsegmentoEnergia,
    TendenciaPDD,
    TipoAcao,
    TipoProvento,
)
from src.domain.qualidade import avaliar_qualidade
from src.domain.valuation import avaliar_ativo

DATA_REF = date(2026, 6, 15)
PARAMS = ParametrosGlobais()


def _balancos_saudaveis(ano_ref: int = 2026, anos_positivos: int = 10) -> tuple[BalancoAnual, ...]:
    lista: list[BalancoAnual] = []
    for i in range(10):
        ano = ano_ref - 10 + i
        lucro = Decimal("1000000000") if i < anos_positivos else Decimal("-50000000")
        lista.append(
            BalancoAnual(
                ano_fiscal=ano,
                lucro_liquido_recorrente=lucro,
                lpa_recorrente=Decimal("4.00"),
            )
        )
    return tuple(lista)


def _proventos_5_anos(
    ano_ref: int = 2026, pular_ano: int | None = None
) -> tuple[ProventoEvento, ...]:
    eventos: list[ProventoEvento] = []
    for ano in range(ano_ref - 5, ano_ref):
        if ano == pular_ano:
            continue
        eventos.append(
            ProventoEvento(
                tipo=TipoProvento.DIVIDENDO,
                data_com=date(ano, 5, 10),
                data_pagamento=date(ano, 5, 25),
                valor_bruto_ajustado=Decimal("2.00"),
            )
        )
    return tuple(eventos)


def _ativo_banco_base() -> AtivoDados:
    return AtivoDados(
        ticker="BBAS3",
        nome="Banco do Brasil",
        setor_besst=SetorBESST.BANCOS,
        tipo_acao=TipoAcao.ON,
        tag_along=Decimal("1.00"),
        peso_alvo=Decimal("0.15"),
        em_carteira=True,
        tese_ativa=True,
        data_ultima_auditoria_manual=date(2026, 5, 1),
        preco_atual=Decimal("20.00"),
        adtv_21d=Decimal("250000000.00"),
        balancos_anuais=_balancos_saudaveis(),
        indicadores_trimestrais=(
            IndicadorTrimestral(
                ano=2026,
                trimestre=1,
                lpa_12m=Decimal("5.00"),
                roe=Decimal("0.18"),
                indice_basileia=Decimal("0.145"),
                p_vp=Decimal("0.95"),
                pdd_tendencia=TendenciaPDD.ESTAVEL,
            ),
            IndicadorTrimestral(
                ano=2025,
                trimestre=4,
                lpa_12m=Decimal("4.90"),
                roe=Decimal("0.19"),
                indice_basileia=Decimal("0.148"),
                p_vp=Decimal("0.92"),
                pdd_tendencia=TendenciaPDD.DECRESCENTE,
            ),
        ),
        proventos=_proventos_5_anos(),
    )


def test_camada1_aprovada_com_8_de_10_anos_lucrativos() -> None:
    ativo = replace(_ativo_banco_base(), balancos_anuais=_balancos_saudaveis(anos_positivos=8))
    res = avaliar_qualidade(ativo, PARAMS, DATA_REF)
    assert res.elegivel_camada1 is True
    assert res.quarentena is False
    assert res.sinal_verde_setor is True


def test_rn02_falha_com_7_de_10_anos_lucrativos() -> None:
    ativo = replace(
        _ativo_banco_base(),
        em_carteira=False,
        balancos_anuais=_balancos_saudaveis(anos_positivos=7),
    )
    res = avaliar_qualidade(ativo, PARAMS, DATA_REF)
    assert res.elegivel_camada1 is False
    assert any(m.regra == "RN-02" for m in res.motivos)
    assert res.quarentena is False

    # Se já está em carteira, quebra de Camada 1 leva para Quarentena
    ativo_em_carteira = replace(ativo, em_carteira=True)
    res_carteira = avaliar_qualidade(ativo_em_carteira, PARAMS, DATA_REF)
    assert res_carteira.quarentena is True


def test_rn03_falha_quando_falta_um_ano_de_provento_nos_ultimos_5() -> None:
    ativo = replace(
        _ativo_banco_base(),
        em_carteira=False,
        proventos=_proventos_5_anos(pular_ano=2023),
    )
    res = avaliar_qualidade(ativo, PARAMS, DATA_REF)
    assert res.elegivel_camada1 is False
    assert any(m.regra == "RN-03" for m in res.motivos)


def test_rn04_e_rn05_liquidez_e_tag_along() -> None:
    ativo = replace(
        _ativo_banco_base(),
        em_carteira=False,
        adtv_21d=Decimal("4999999.99"),
        tag_along=Decimal("0.79"),
    )
    res = avaliar_qualidade(ativo, PARAMS, DATA_REF)
    assert res.elegivel_camada1 is False
    regras = {m.regra for m in res.motivos}
    assert "RN-04" in regras
    assert "RN-05" in regras


def test_rn16_e_rn17_bancos_sinal_verde_pvp_media_e_quarentenas() -> None:
    # P/VP = 1.7x mas abaixo da média de 5 anos (1.9x) -> ainda sinal verde
    ativo_pvp_ok = replace(
        _ativo_banco_base(),
        indicadores_trimestrais=(
            IndicadorTrimestral(
                ano=2026,
                trimestre=1,
                lpa_12m=Decimal("5.00"),
                roe=Decimal("0.20"),
                indice_basileia=Decimal("0.14"),
                p_vp=Decimal("1.70"),
                p_vp_media_5a=Decimal("1.90"),
                pdd_tendencia=TendenciaPDD.ESTAVEL,
            ),
        ),
    )
    assert avaliar_qualidade(ativo_pvp_ok, PARAMS, DATA_REF).sinal_verde_setor is True

    # P/VP = 1.8975 sem média 5a, mas ROE / P/VP >= 10% (ITUB4: 20,96% / 1,8975 = 11,05%)
    ativo_roe_pvp_ok = replace(
        _ativo_banco_base(),
        indicadores_trimestrais=(
            IndicadorTrimestral(
                ano=2026,
                trimestre=1,
                lpa_12m=Decimal("5.00"),
                roe=Decimal("0.2096"),
                indice_basileia=Decimal("0.14"),
                p_vp=Decimal("1.8975"),
                pdd_tendencia=TendenciaPDD.ESTAVEL,
            ),
        ),
    )
    assert avaliar_qualidade(ativo_roe_pvp_ok, PARAMS, DATA_REF).sinal_verde_setor is True

    # P/VP = 1.80 sem média 5a e ROE / P/VP = 8,89% < 10% -> não passa sinal verde
    ativo_roe_pvp_falha = replace(
        _ativo_banco_base(),
        indicadores_trimestrais=(
            IndicadorTrimestral(
                ano=2026,
                trimestre=1,
                lpa_12m=Decimal("5.00"),
                roe=Decimal("0.16"),
                indice_basileia=Decimal("0.14"),
                p_vp=Decimal("1.80"),
                pdd_tendencia=TendenciaPDD.ESTAVEL,
            ),
        ),
    )
    assert avaliar_qualidade(ativo_roe_pvp_falha, PARAMS, DATA_REF).sinal_verde_setor is False

    # ROE = 14,2% (>= 14%) -> sinal verde; ROE = 13,5% (< 14%) -> alerta
    ativo_roe_142 = replace(
        _ativo_banco_base(),
        indicadores_trimestrais=(
            IndicadorTrimestral(
                ano=2026,
                trimestre=1,
                lpa_12m=Decimal("5.00"),
                roe=Decimal("0.142"),
                indice_basileia=Decimal("0.14"),
                p_vp=Decimal("1.20"),
                pdd_tendencia=TendenciaPDD.ESTAVEL,
            ),
        ),
    )
    assert avaliar_qualidade(ativo_roe_142, PARAMS, DATA_REF).sinal_verde_setor is True

    ativo_roe_135 = replace(
        _ativo_banco_base(),
        indicadores_trimestrais=(
            IndicadorTrimestral(
                ano=2026,
                trimestre=1,
                lpa_12m=Decimal("5.00"),
                roe=Decimal("0.135"),
                indice_basileia=Decimal("0.14"),
                p_vp=Decimal("1.20"),
                pdd_tendencia=TendenciaPDD.ESTAVEL,
            ),
        ),
    )
    res_135 = avaliar_qualidade(ativo_roe_135, PARAMS, DATA_REF)
    assert res_135.quarentena is False
    assert res_135.sinal_verde_setor is False

    # ROE < 10% por apenas 1 trimestre -> ALERTA, ainda não é Quarentena
    ativo_roe_1t = replace(
        _ativo_banco_base(),
        indicadores_trimestrais=(
            IndicadorTrimestral(
                ano=2026,
                trimestre=1,
                lpa_12m=Decimal("5.00"),
                roe=Decimal("0.09"),
                indice_basileia=Decimal("0.14"),
                p_vp=Decimal("1.00"),
            ),
            IndicadorTrimestral(
                ano=2025,
                trimestre=4,
                lpa_12m=Decimal("5.00"),
                roe=Decimal("0.16"),
                indice_basileia=Decimal("0.14"),
                p_vp=Decimal("1.00"),
            ),
        ),
    )
    res_1t = avaliar_qualidade(ativo_roe_1t, PARAMS, DATA_REF)
    assert res_1t.quarentena is False
    assert res_1t.sinal_verde_setor is False

    # ROE < 10% por 2 trimestres consecutivos -> QUARENTENA (RN-17)
    ativo_roe_2t = replace(
        _ativo_banco_base(),
        indicadores_trimestrais=(
            IndicadorTrimestral(
                ano=2026,
                trimestre=1,
                lpa_12m=Decimal("5.00"),
                roe=Decimal("0.09"),
                indice_basileia=Decimal("0.14"),
                p_vp=Decimal("1.00"),
            ),
            IndicadorTrimestral(
                ano=2025,
                trimestre=4,
                lpa_12m=Decimal("5.00"),
                roe=Decimal("0.08"),
                indice_basileia=Decimal("0.14"),
                p_vp=Decimal("1.00"),
            ),
        ),
    )
    res_2t = avaliar_qualidade(ativo_roe_2t, PARAMS, DATA_REF)
    assert res_2t.quarentena is True
    assert any(m.regra == "RN-17" and m.nivel == NivelAlerta.VERMELHO for m in res_2t.motivos)

    # Basileia < 11.5% -> QUARENTENA (RN-17)
    ativo_basileia = replace(
        _ativo_banco_base(),
        indicadores_trimestrais=(
            IndicadorTrimestral(
                ano=2026,
                trimestre=1,
                lpa_12m=Decimal("5.00"),
                roe=Decimal("0.18"),
                indice_basileia=Decimal("0.114"),
                p_vp=Decimal("1.00"),
            ),
        ),
    )
    assert avaliar_qualidade(ativo_basileia, PARAMS, DATA_REF).quarentena is True


def test_rn18_e_rn19_energia_transmissora_vs_integrada_e_quarentena() -> None:
    transmissora = AtivoDados(
        ticker="TAEE11",
        nome="Taesa",
        setor_besst=SetorBESST.ENERGIA,
        subsegmento=SubsegmentoEnergia.TRANSMISSAO,
        tipo_acao=TipoAcao.UNIT,
        tag_along=Decimal("1.00"),
        peso_alvo=Decimal("0.15"),
        data_ultima_auditoria_manual=date(2026, 5, 1),
        preco_atual=Decimal("32.00"),
        adtv_21d=Decimal("50000000"),
        balancos_anuais=_balancos_saudaveis(),
        proventos=_proventos_5_anos(),
        indicadores_trimestrais=(
            IndicadorTrimestral(
                ano=2026,
                trimestre=1,
                lpa_12m=Decimal("3.80"),
                divida_liquida_ebitda=Decimal("3.65"),
                margem_ebitda=Decimal("0.58"),
                prazo_medio_concessao_anos=Decimal("12.0"),
            ),
        ),
    )
    # Transmissora tolera até 3.8x e margem >= 55%
    assert avaliar_qualidade(transmissora, PARAMS, DATA_REF).sinal_verde_setor is True

    # Integrada com 3.65x não passa no sinal verde de 3.5x
    integrada = replace(transmissora, subsegmento=SubsegmentoEnergia.INTEGRADA)
    res_int = avaliar_qualidade(integrada, PARAMS, DATA_REF)
    assert res_int.quarentena is False
    assert res_int.sinal_verde_setor is False

    # Dívida > 4.0x -> QUARENTENA (RN-19)
    endividada = replace(
        transmissora,
        indicadores_trimestrais=(
            replace(transmissora.indicadores_trimestrais[0], divida_liquida_ebitda=Decimal("4.10")),
        ),
    )
    assert avaliar_qualidade(endividada, PARAMS, DATA_REF).quarentena is True

    # Concessão < 4 anos -> QUARENTENA (RN-19)
    concessao_curta = replace(
        transmissora,
        indicadores_trimestrais=(
            replace(
                transmissora.indicadores_trimestrais[0],
                prazo_medio_concessao_anos=Decimal("3.5"),
            ),
        ),
    )
    assert avaliar_qualidade(concessao_curta, PARAMS, DATA_REF).quarentena is True


def test_rn20_e_rn21_saneamento() -> None:
    saneamento = AtivoDados(
        ticker="SAPR11",
        nome="Sanepar",
        setor_besst=SetorBESST.SANEAMENTO,
        tipo_acao=TipoAcao.UNIT,
        tag_along=Decimal("1.00"),
        peso_alvo=Decimal("0.10"),
        data_ultima_auditoria_manual=date(2026, 5, 1),
        preco_atual=Decimal("25.00"),
        adtv_21d=Decimal("30000000"),
        balancos_anuais=_balancos_saudaveis(),
        proventos=_proventos_5_anos(),
        indicadores_trimestrais=(
            IndicadorTrimestral(
                ano=2026,
                trimestre=1,
                lpa_12m=Decimal("4.20"),
                divida_liquida_ebitda=Decimal("2.10"),
                reajuste_tarifario_regular=True,
                aderente_universalizacao=True,
            ),
        ),
    )
    assert avaliar_qualidade(saneamento, PARAMS, DATA_REF).sinal_verde_setor is True

    intervencao = replace(
        saneamento,
        flags_quarentena=FlagsQuarentena(intervencao_politica_tarifa=True),
    )
    assert avaliar_qualidade(intervencao, PARAMS, DATA_REF).quarentena is True


def test_rn22_e_rn23_seguros() -> None:
    seguradora = AtivoDados(
        ticker="CXSE3",
        nome="Caixa Seguridade",
        setor_besst=SetorBESST.SEGUROS,
        tipo_acao=TipoAcao.ON,
        tag_along=Decimal("1.00"),
        peso_alvo=Decimal("0.15"),
        data_ultima_auditoria_manual=date(2026, 5, 1),
        preco_atual=Decimal("14.00"),
        adtv_21d=Decimal("70000000"),
        balancos_anuais=_balancos_saudaveis(),
        proventos=_proventos_5_anos(),
        indicadores_trimestrais=(
            IndicadorTrimestral(
                ano=2026,
                trimestre=1,
                lpa_12m=Decimal("1.50"),
                indice_combinado=Decimal("0.72"),
                roe=Decimal("0.28"),
                crescimento_real_premios=Decimal("0.07"),
            ),
        ),
    )
    assert avaliar_qualidade(seguradora, PARAMS, DATA_REF).sinal_verde_setor is True

    combinado_100 = replace(
        seguradora,
        indicadores_trimestrais=(
            replace(seguradora.indicadores_trimestrais[0], indice_combinado=Decimal("1.01")),
        ),
    )
    assert avaliar_qualidade(combinado_100, PARAMS, DATA_REF).quarentena is True


def test_rn24_e_rn25_telecom() -> None:
    telecom = AtivoDados(
        ticker="VIVT3",
        nome="Telefônica Brasil",
        setor_besst=SetorBESST.TELECOM,
        tipo_acao=TipoAcao.ON,
        tag_along=Decimal("1.00"),
        peso_alvo=Decimal("0.10"),
        data_ultima_auditoria_manual=date(2026, 5, 1),
        preco_atual=Decimal("48.00"),
        adtv_21d=Decimal("120000000"),
        balancos_anuais=_balancos_saudaveis(),
        proventos=_proventos_5_anos(),
        indicadores_trimestrais=(
            IndicadorTrimestral(
                ano=2026,
                trimestre=1,
                lpa_12m=Decimal("3.40"),
                divida_liquida_ebitda=Decimal("1.80"),
                capex_receita=Decimal("0.16"),
                fcl_12m=Decimal("6500000000"),
                proventos_pagos_12m=Decimal("5200000000"),
            ),
            IndicadorTrimestral(
                ano=2025,
                trimestre=4,
                lpa_12m=Decimal("3.30"),
                divida_liquida_ebitda=Decimal("1.75"),
                capex_receita=Decimal("0.16"),
                fcl_12m=Decimal("6200000000"),
                proventos_pagos_12m=Decimal("5000000000"),
            ),
        ),
    )
    assert avaliar_qualidade(telecom, PARAMS, DATA_REF).sinal_verde_setor is True

    # FCL negativo recorrente (2 trimestres) -> QUARENTENA (RN-25)
    fcl_neg_2t = replace(
        telecom,
        indicadores_trimestrais=(
            replace(telecom.indicadores_trimestrais[0], fcl_12m=Decimal("-100")),
            replace(telecom.indicadores_trimestrais[1], fcl_12m=Decimal("-200")),
        ),
    )
    assert avaliar_qualidade(fcl_neg_2t, PARAMS, DATA_REF).quarentena is True


def test_rn26_trava_100_dias_e_fail_safe_dado_ausente() -> None:
    # Exatamente 100 dias -> ainda válido
    ativo_100d = replace(_ativo_banco_base(), data_ultima_auditoria_manual=date(2026, 3, 7))
    assert (DATA_REF - date(2026, 3, 7)).days == 100
    assert avaliar_qualidade(ativo_100d, PARAMS, DATA_REF).bloqueado_revisao is False

    # 101 dias -> BLOQUEADO_REVISAO
    ativo_101d = replace(_ativo_banco_base(), data_ultima_auditoria_manual=date(2026, 3, 6))
    assert (DATA_REF - date(2026, 3, 6)).days == 101
    av_101 = avaliar_ativo(ativo_101d, Decimal("0.06"), PARAMS, DATA_REF)
    assert av_101.estado == EstadoAtivo.BLOQUEADO_REVISAO

    # Dado setorial obrigatório ausente (roe=None) -> Fail-Safe (BLOQUEADO_REVISAO)
    ativo_sem_roe = replace(
        _ativo_banco_base(),
        indicadores_trimestrais=(
            IndicadorTrimestral(
                ano=2026,
                trimestre=1,
                lpa_12m=Decimal("5.00"),
                roe=None,
                indice_basileia=Decimal("0.14"),
                p_vp=Decimal("1.00"),
            ),
        ),
    )
    av_ausente = avaliar_ativo(ativo_sem_roe, Decimal("0.06"), PARAMS, DATA_REF)
    assert av_ausente.qualidade.dados_ausentes is True
    assert av_ausente.estado == EstadoAtivo.BLOQUEADO_REVISAO

    # Sem auditoria manual: bloqueado quando em_carteira=True, liberado p/ triagem se False
    ativo_sem_aud_carteira = replace(
        _ativo_banco_base(), em_carteira=True, data_ultima_auditoria_manual=None
    )
    assert avaliar_qualidade(ativo_sem_aud_carteira, PARAMS, DATA_REF).bloqueado_revisao is True

    ativo_sem_aud_radar = replace(
        _ativo_banco_base(), em_carteira=False, data_ultima_auditoria_manual=None
    )
    assert avaliar_qualidade(ativo_sem_aud_radar, PARAMS, DATA_REF).bloqueado_revisao is False


def test_rn34_exclusao_estrita_de_empresas_estatais() -> None:
    estatal_fora = replace(_ativo_banco_base(), em_carteira=False, eh_estatal=True)
    res_fora = avaliar_qualidade(estatal_fora, PARAMS, DATA_REF)
    assert res_fora.elegivel_camada1 is False
    assert any(m.regra == "RN-34" and m.nivel == NivelAlerta.VERMELHO for m in res_fora.motivos)
    av_fora = avaliar_ativo(estatal_fora, Decimal("0.06"), PARAMS, DATA_REF)
    assert av_fora.estado == EstadoAtivo.BLOQUEADO_REVISAO

    # Estatal já em carteira vai imediatamente para Quarentena
    estatal_carteira = replace(estatal_fora, em_carteira=True)
    av_cart = avaliar_ativo(estatal_carteira, Decimal("0.06"), PARAMS, DATA_REF)
    assert av_cart.qualidade.quarentena is True
    assert av_cart.estado == EstadoAtivo.QUARENTENA_REVISAO


def test_indicador_nicho_ausente_nao_bloqueia_triagem_mas_alerta() -> None:
    # Banco sem Basileia (vindo apenas do Yahoo Finance) gera ALERTA mas não DADO_AUSENTE
    banco_yf = replace(
        _ativo_banco_base(),
        indicadores_trimestrais=(
            IndicadorTrimestral(
                ano=2026,
                trimestre=1,
                lpa_12m=Decimal("5.00"),
                roe=Decimal("0.20"),
                indice_basileia=None,
                p_vp=Decimal("1.20"),
            ),
        ),
    )
    res = avaliar_qualidade(banco_yf, PARAMS, DATA_REF)
    assert res.dados_ausentes is False
    assert res.sinal_verde_setor is True
    assert any("Basileia" in m.descricao and m.nivel == NivelAlerta.ALERTA for m in res.motivos)
