"""Estágio 2 — Valuation, Filtros Anti-Extraordinários (IQR/Payout) e Preço-Teto Dinâmico."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from src.domain.models import (
    ONE,
    ZERO,
    AtivoDados,
    AvaliacaoAtivo,
    BalancoAnual,
    DetalheAnoValuation,
    EstadoAtivo,
    MotivoAvaliacao,
    NivelAlerta,
    ParametrosGlobais,
    ResultadoValuation,
    TipoProvento,
    quantize_6,
)
from src.domain.qualidade import avaliar_qualidade

TETO_PAYOUT_FATOR = Decimal("1.10")
IQR_MULTIPLICADOR = Decimal("1.5")
PESOS_5_ANOS = (Decimal("1"), Decimal("2"), Decimal("3"), Decimal("4"), Decimal("5"))
SOMA_PESOS_5_ANOS = Decimal("15")


def normalizar_provento_liquido(
    valor_bruto: Decimal,
    tipo: TipoProvento,
    aliquota_ir_jcp: Decimal,
) -> Decimal:
    """RN-06: Converte provento bruto para valor líquido efetivo no caixa."""
    if tipo == TipoProvento.JCP:
        return quantize_6(valor_bruto * (ONE - aliquota_ir_jcp))
    return quantize_6(valor_bruto)


def percentil_linear(valores_ordenados: list[Decimal], percentil: Decimal) -> Decimal:
    """Calcula percentil inclusivo por interpolação linear determinística em Decimal."""
    if not valores_ordenados:
        raise ValueError("Lista de valores para cálculo de percentil não pode ser vazia.")
    n = len(valores_ordenados)
    if n == 1:
        return valores_ordenados[0]

    posicao = percentil * Decimal(n - 1)
    idx_inf = int(posicao)
    idx_sup = min(idx_inf + 1, n - 1)
    fracao = posicao - Decimal(idx_inf)
    return quantize_6(
        valores_ordenados[idx_inf]
        + fracao * (valores_ordenados[idx_sup] - valores_ordenados[idx_inf])
    )


def _aplicar_teto_payout_anual(
    bruto_anual: Decimal,
    liquido_anual: Decimal,
    balanco: BalancoAnual | None,
) -> tuple[Decimal, bool]:
    """RN-09: Corta excedente quando o provento bruto anual superar 110% do lucro recorrente."""
    if balanco is None or bruto_anual <= ZERO:
        return liquido_anual, False

    lpa = balanco.lpa_recorrente
    if (
        lpa is None
        and balanco.lucro_liquido_recorrente is not None
        and balanco.acoes_totais is not None
        and balanco.acoes_totais > ZERO
    ):
        lpa = balanco.lucro_liquido_recorrente / balanco.acoes_totais

    if lpa is not None:
        if lpa <= ZERO:
            return ZERO, True
        teto_bruto = lpa * TETO_PAYOUT_FATOR
        if bruto_anual > teto_bruto:
            fator_corte = teto_bruto / bruto_anual
            return quantize_6(liquido_anual * fator_corte), True
        return liquido_anual, False

    # Fallback em nível de empresa (proventos totais vs lucro líquido recorrente)
    if (
        balanco.lucro_liquido_recorrente is not None
        and balanco.proventos_brutos_totais is not None
        and balanco.proventos_brutos_totais > ZERO
    ):
        if balanco.lucro_liquido_recorrente <= ZERO:
            return ZERO, True
        teto_total = balanco.lucro_liquido_recorrente * TETO_PAYOUT_FATOR
        if balanco.proventos_brutos_totais > teto_total:
            fator_corte = teto_total / balanco.proventos_brutos_totais
            return quantize_6(liquido_anual * fator_corte), True

    return liquido_anual, False


def _obter_lpa_12m_mais_recente(ativo: AtivoDados) -> Decimal | None:
    if not ativo.indicadores_trimestrais:
        return None
    ordenados = sorted(
        ativo.indicadores_trimestrais,
        key=lambda item: (item.ano, item.trimestre),
        reverse=True,
    )
    return ordenados[0].lpa_12m


def calcular_valuation(
    ativo: AtivoDados,
    taxa_ntnb: Decimal,
    params: ParametrosGlobais,
    data_ref: date,
) -> ResultadoValuation | None:
    """Executa RN-06 a RN-15 em aritmética Decimal pura.

    Retorna ``None`` se faltarem ``preco_atual`` positivo ou ``lpa_12m`` recente.
    """
    if ativo.preco_atual is None or ativo.preco_atual <= ZERO:
        return None

    lpa_12m = _obter_lpa_12m_mais_recente(ativo)
    if lpa_12m is None:
        return None

    # RN-11: Janela fechada dos últimos 5 anos fiscais completos
    anos = [data_ref.year - 5 + i for i in range(5)]
    balancos_por_ano = {b.ano_fiscal: b for b in ativo.balancos_anuais}

    bruto_por_ano: dict[int, Decimal] = {ano: ZERO for ano in anos}
    liquido_por_ano: dict[int, Decimal] = {ano: ZERO for ano in anos}

    for prov in ativo.proventos:
        # RN-08: Descarta proventos extraordinários explicitamente marcados
        if prov.eh_extraordinario:
            continue
        ano_pag = prov.data_pagamento.year
        if ano_pag not in bruto_por_ano:
            continue
        bruto_por_ano[ano_pag] += prov.valor_bruto_ajustado
        liquido_por_ano[ano_pag] += normalizar_provento_liquido(
            valor_bruto=prov.valor_bruto_ajustado,
            tipo=prov.tipo,
            aliquota_ir_jcp=params.aliquota_ir_jcp,
        )

    # RN-09: Teto de payout anual (110% do lucro recorrente)
    pos_payout: dict[int, tuple[Decimal, bool]] = {}
    for ano in anos:
        pos_payout[ano] = _aplicar_teto_payout_anual(
            bruto_anual=quantize_6(bruto_por_ano[ano]),
            liquido_anual=quantize_6(liquido_por_ano[ano]),
            balanco=balancos_por_ano.get(ano),
        )

    # RN-10: Filtro estatístico IQR (winsorization)
    serie_ordenada = sorted(pos_payout[ano][0] for ano in anos)
    q1 = percentil_linear(serie_ordenada, Decimal("0.25"))
    q3 = percentil_linear(serie_ordenada, Decimal("0.75"))
    iqr = q3 - q1
    limite_superior_iqr = quantize_6(q3 + IQR_MULTIPLICADOR * iqr)

    detalhes: list[DetalheAnoValuation] = []
    soma_ponderada = ZERO
    for peso, ano in zip(PESOS_5_ANOS, anos, strict=True):
        liq_payout, cortado_payout = pos_payout[ano]
        cortado_iqr = liq_payout > limite_superior_iqr
        liq_iqr = limite_superior_iqr if cortado_iqr else liq_payout

        detalhes.append(
            DetalheAnoValuation(
                ano=ano,
                bruto_recorrente=quantize_6(bruto_por_ano[ano]),
                liquido_antes_teto=quantize_6(liquido_por_ano[ano]),
                liquido_pos_payout=liq_payout,
                liquido_pos_iqr=liq_iqr,
                cortado_payout=cortado_payout,
                cortado_iqr=cortado_iqr,
            )
        )
        soma_ponderada += peso * liq_iqr

    # RN-12: Média ponderada conservadora [1, 2, 3, 4, 5]
    dpa_base = quantize_6(soma_ponderada / SOMA_PESOS_5_ANOS)

    # RN-13: Trava de sustentabilidade atual (<= 110% do LPA 12m)
    teto_sustentavel = max(ZERO, quantize_6(lpa_12m * TETO_PAYOUT_FATOR))
    trava_lpa_aplicada = dpa_base > teto_sustentavel
    dpa_proj = teto_sustentavel if trava_lpa_aplicada else dpa_base

    # RN-14: Yield Alvo ancorado na NTN-B (com piso Barsi e teto calibrado)
    yield_bruto = max(params.yield_piso_barsi, taxa_ntnb + params.spread_risco_equity)
    if params.yield_alvo_maximo > ZERO:
        yield_bruto = min(yield_bruto, params.yield_alvo_maximo)
    yield_alvo = quantize_6(yield_bruto)

    # RN-15: Preço-Teto e Margem de Segurança
    preco_teto = quantize_6(dpa_proj / yield_alvo)
    if preco_teto > ZERO:
        margem_seguranca = quantize_6((preco_teto - ativo.preco_atual) / preco_teto)
    else:
        margem_seguranca = Decimal("-1.000000")

    return ResultadoValuation(
        dpa_base=dpa_base,
        dpa_proj=dpa_proj,
        yield_alvo=yield_alvo,
        preco_teto=preco_teto,
        preco_atual=quantize_6(ativo.preco_atual),
        margem_seguranca=margem_seguranca,
        q1=q1,
        q3=q3,
        limite_superior_iqr=limite_superior_iqr,
        trava_lpa_aplicada=trava_lpa_aplicada,
        serie_anual=tuple(detalhes),
    )


def avaliar_ativo(
    ativo: AtivoDados,
    taxa_ntnb: Decimal,
    params: ParametrosGlobais,
    data_ref: date,
) -> AvaliacaoAtivo:
    """Executa Estágio 1 + Estágio 2 e resolve a Máquina de 4 Estados."""
    qualidade = avaliar_qualidade(ativo=ativo, params=params, data_ref=data_ref)
    valuation = calcular_valuation(
        ativo=ativo,
        taxa_ntnb=taxa_ntnb,
        params=params,
        data_ref=data_ref,
    )

    motivos = list(qualidade.motivos)

    if valuation is None:
        motivos.append(
            MotivoAvaliacao(
                regra="RN-15",
                nivel=NivelAlerta.DADO_AUSENTE,
                descricao="Cotação atual ou LPA 12m ausente para cálculo do Preço-Teto.",
            )
        )

    # Precedência estrita da Máquina de 4 Estados:
    # 1. QUARENTENA_REVISAO (Gatilhos Vermelhos / tese inativa / quebra grave em carteira)
    # 2. BLOQUEADO_REVISAO (Camada 1 fora de carteira, >100d, dado ausente ou alerta setorial)
    # 3. APROVADO_APORTE (P_atual <= P_teto e P_teto > 0)
    # 4. AGUARDAR_PRECO (P_atual > P_teto)
    if qualidade.quarentena:
        estado = EstadoAtivo.QUARENTENA_REVISAO
    elif (
        not qualidade.elegivel_camada1
        or qualidade.dados_ausentes
        or qualidade.bloqueado_revisao
        or not qualidade.sinal_verde_setor
        or valuation is None
    ):
        estado = EstadoAtivo.BLOQUEADO_REVISAO
    elif valuation.preco_teto > ZERO and valuation.preco_atual <= valuation.preco_teto:
        estado = EstadoAtivo.APROVADO_APORTE
        motivos.append(
            MotivoAvaliacao(
                regra="RN-15",
                nivel=NivelAlerta.VERDE,
                descricao=(
                    f"Cotação (R$ {valuation.preco_atual}) <= Preço-Teto "
                    f"(R$ {valuation.preco_teto}); MS={valuation.margem_seguranca}."
                ),
            )
        )
    else:
        estado = EstadoAtivo.AGUARDAR_PRECO
        motivos.append(
            MotivoAvaliacao(
                regra="RN-29",
                nivel=NivelAlerta.ALERTA,
                descricao=(
                    f"Cotação (R$ {valuation.preco_atual}) acima do Preço-Teto "
                    f"(R$ {valuation.preco_teto}). Aguardar margem de segurança."
                ),
            )
        )

    return AvaliacaoAtivo(
        ticker=ativo.ticker,
        setor_besst=ativo.setor_besst,
        estado=estado,
        qualidade=qualidade,
        valuation=valuation,
        motivos=tuple(motivos),
    )
