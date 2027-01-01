"""Estágio 3 — Calendário de 12 Meses, Score S_i e Alocador Mensal (RN-27, RN-28, RN-30..RN-33)."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from decimal import Decimal

from src.domain.models import (
    ONE,
    ZERO,
    AvaliacaoAtivo,
    CandidatoScore,
    EstadoAtivo,
    ItemAporte,
    ParametrosGlobais,
    PlanoAporte,
    PosicaoCarteira,
    ProventoEvento,
    SetorBESST,
    quantize_6,
)

PESO_MS = Decimal("0.60")
PESO_GAP = Decimal("0.40")
BONUS_COBERTURA = Decimal("0.30")
TETO_MS_NORM = Decimal("0.30")
TETO_GAP_NORM = Decimal("0.15")


def mapear_meses_habituais(
    proventos: Sequence[ProventoEvento],
    ano_ref: int,
) -> tuple[int, ...]:
    """RN-30 e RN-31: Mês pagador habitual se houve crédito em >= 2 dos últimos 3 anos fechados."""
    anos_validos = {ano_ref - 3, ano_ref - 2, ano_ref - 1}
    anos_por_mes: dict[int, set[int]] = defaultdict(set)

    for prov in proventos:
        if prov.eh_extraordinario or prov.valor_bruto_ajustado <= ZERO:
            continue
        ano_pag = prov.data_pagamento.year
        if ano_pag in anos_validos:
            anos_por_mes[prov.data_pagamento.month].add(ano_pag)

    return tuple(sorted(mes for mes, anos in anos_por_mes.items() if len(anos) >= 2))


def identificar_meses_descobertos(
    posicoes: Sequence[PosicaoCarteira],
    meses_habituais_por_ticker: Mapping[str, Sequence[int]],
    piso_mensal_dividendos: Decimal = ZERO,
    renda_mensal_projetada: Mapping[int, Decimal] | None = None,
) -> tuple[int, ...]:
    """Identifica meses (1..12) sem pagador habitual ou abaixo do piso mensal desejado."""
    if piso_mensal_dividendos > ZERO and renda_mensal_projetada is not None:
        return tuple(
            mes
            for mes in range(1, 13)
            if renda_mensal_projetada.get(mes, ZERO) < piso_mensal_dividendos
        )

    meses_cobertos: set[int] = set()
    for pos in posicoes:
        if pos.quantidade > ZERO:
            meses_cobertos.update(meses_habituais_por_ticker.get(pos.ticker, ()))
    return tuple(mes for mes in range(1, 13) if mes not in meses_cobertos)


def calcular_cobertura(
    meses_habituais: Sequence[int],
    meses_descobertos: Sequence[int],
) -> Decimal:
    """Proporção de meses descobertos preenchidos historicamente pelo ativo."""
    if not meses_descobertos:
        return ZERO
    preenchidos = len(set(meses_habituais) & set(meses_descobertos))
    return quantize_6(Decimal(preenchidos) / Decimal(len(meses_descobertos)))


def _normalizar_ms(margem_seguranca: Decimal) -> Decimal:
    if margem_seguranca <= ZERO:
        return ZERO
    return quantize_6(min(margem_seguranca / TETO_MS_NORM, ONE))


def _normalizar_gap(peso_alvo: Decimal, peso_pos_aporte: Decimal) -> Decimal:
    gap = peso_alvo - peso_pos_aporte
    if gap <= ZERO:
        return ZERO
    return quantize_6(min(gap / TETO_GAP_NORM, ONE))


def simular_aporte(
    valor_disponivel: Decimal,
    avaliacoes: Sequence[AvaliacaoAtivo],
    posicoes: Sequence[PosicaoCarteira],
    pesos_alvo: Mapping[str, Decimal],
    meses_habituais_por_ticker: Mapping[str, Sequence[int]],
    params: ParametrosGlobais,
    renda_mensal_projetada: Mapping[int, Decimal] | None = None,
) -> PlanoAporte:
    """Calcula a alocação mensal respeitando RN-27, RN-28 e RN-30..RN-33."""
    valor_disp = quantize_6(valor_disponivel)
    meses_descobertos = identificar_meses_descobertos(
        posicoes=posicoes,
        meses_habituais_por_ticker=meses_habituais_por_ticker,
        piso_mensal_dividendos=params.piso_mensal_dividendos,
        renda_mensal_projetada=renda_mensal_projetada,
    )

    if valor_disp <= ZERO:
        return PlanoAporte(
            valor_disponivel=ZERO,
            destino_selic_total=False,
            itens=(),
            valor_em_acoes=ZERO,
            valor_caixa_selic=ZERO,
            meses_descobertos=meses_descobertos,
            scores=(),
            motivo="Sem valor disponível para aporte no mês.",
        )

    aprovados = [
        av
        for av in avaliacoes
        if av.estado == EstadoAtivo.APROVADO_APORTE and av.valuation is not None
    ]

    # RN-28: Regra do Caixa de Oportunidade
    if not aprovados:
        return PlanoAporte(
            valor_disponivel=valor_disp,
            destino_selic_total=True,
            itens=(),
            valor_em_acoes=ZERO,
            valor_caixa_selic=valor_disp,
            meses_descobertos=meses_descobertos,
            scores=(),
            motivo=(
                "Nenhum ativo aprovado abaixo do Preço-Teto dinâmico (RN-28). "
                "Direcionar 100% do aporte ao Caixa de Oportunidade (Tesouro Selic / LFT)."
            ),
        )

    pos_por_ticker = {pos.ticker: pos for pos in posicoes}
    patrimonio_atual = sum((pos.valor_atual for pos in posicoes), start=ZERO)
    patrimonio_pos_aporte = patrimonio_atual + valor_disp

    valor_por_setor: dict[SetorBESST, Decimal] = defaultdict(lambda: ZERO)
    for pos in posicoes:
        valor_por_setor[pos.setor_besst] += pos.valor_atual

    # Calcula Score S_i para cada ativo APROVADO_APORTE
    scores_calculados: list[tuple[CandidatoScore, AvaliacaoAtivo]] = []
    for av in aprovados:
        assert av.valuation is not None
        posicao = pos_por_ticker.get(av.ticker)
        valor_ativo_atual = posicao.valor_atual if posicao is not None else ZERO
        peso_pos_aporte = (
            valor_ativo_atual / patrimonio_pos_aporte if patrimonio_pos_aporte > ZERO else ZERO
        )
        peso_alvo = pesos_alvo.get(av.ticker, posicao.peso_alvo if posicao is not None else ZERO)

        ms_norm = _normalizar_ms(av.valuation.margem_seguranca)
        gap_norm = _normalizar_gap(peso_alvo, peso_pos_aporte)
        meses_hab = tuple(meses_habituais_por_ticker.get(av.ticker, ()))
        cobertura = calcular_cobertura(meses_hab, meses_descobertos)

        base = PESO_MS * ms_norm + PESO_GAP * gap_norm
        score = quantize_6(base * (ONE + BONUS_COBERTURA * cobertura))

        scores_calculados.append(
            (
                CandidatoScore(
                    ticker=av.ticker,
                    setor_besst=av.setor_besst,
                    margem_seguranca=av.valuation.margem_seguranca,
                    ms_norm=ms_norm,
                    gap_norm=gap_norm,
                    cobertura=cobertura,
                    score=score,
                    meses_habituais=meses_hab,
                ),
                av,
            )
        )

    # Ordenação determinística: maior score -> maior MS -> ticker
    scores_calculados.sort(
        key=lambda par: (-par[0].score, -par[0].margem_seguranca, par[0].ticker)
    )
    todos_scores = tuple(par[0] for par in scores_calculados)

    # RN-27: Verifica folga de concentração (20% por ativo / 35% por setor)
    teto_ativo_brl = params.peso_max_ativo * patrimonio_pos_aporte
    teto_setor_brl = params.peso_max_setor * patrimonio_pos_aporte

    elegiveis_com_folga: list[tuple[CandidatoScore, AvaliacaoAtivo, Decimal]] = []
    for cand, av in scores_calculados:
        assert av.valuation is not None
        valor_ativo_atual = (
            pos_por_ticker[av.ticker].valor_atual if av.ticker in pos_por_ticker else ZERO
        )
        folga_ativo = max(ZERO, teto_ativo_brl - valor_ativo_atual)
        folga_setor = max(ZERO, teto_setor_brl - valor_por_setor[av.setor_besst])
        folga_max = min(folga_ativo, folga_setor)
        if folga_max >= av.valuation.preco_atual:
            elegiveis_com_folga.append((cand, av, folga_max))

    if not elegiveis_com_folga:
        return PlanoAporte(
            valor_disponivel=valor_disp,
            destino_selic_total=True,
            itens=(),
            valor_em_acoes=ZERO,
            valor_caixa_selic=valor_disp,
            meses_descobertos=meses_descobertos,
            scores=todos_scores,
            motivo=(
                "Ativos aprovados atingiram os tetos de concentração "
                "(RN-27: 20% ativo / 35% setor). "
                "Direcionar aporte ao Caixa de Oportunidade (Tesouro Selic / LFT)."
            ),
        )

    # RN-33: No máximo N ativos no mês (padrão 2)
    selecionados = elegiveis_com_folga[: params.max_ativos_aporte_mes]

    # Alocação proporcional ao score com respeito iterativo aos tetos de ativo e setor
    alocado_brl: dict[str, Decimal] = {cand.ticker: ZERO for cand, _, _ in selecionados}
    limitado_teto: dict[str, bool] = {cand.ticker: False for cand, _, _ in selecionados}
    folga_ativo_restante: dict[str, Decimal] = {}
    for cand, av, _ in selecionados:
        valor_ativo_atual = (
            pos_por_ticker[av.ticker].valor_atual if av.ticker in pos_por_ticker else ZERO
        )
        folga_ativo_restante[cand.ticker] = max(ZERO, teto_ativo_brl - valor_ativo_atual)

    folga_setor_restante: dict[SetorBESST, Decimal] = {
        setor: max(ZERO, teto_setor_brl - valor_por_setor[setor])
        for setor in {cand.setor_besst for cand, _, _ in selecionados}
    }

    restante = valor_disp
    ativos_abertos = list(selecionados)

    while restante > ZERO and ativos_abertos:
        soma_scores = sum((cand.score for cand, _, _ in ativos_abertos), start=ZERO)

        # 1) Calcula o valor desejado proporcional ao score (respeitando o teto individual)
        desejado_por_ticker: dict[str, Decimal] = {}
        desejado_por_setor: dict[SetorBESST, Decimal] = defaultdict(lambda: ZERO)
        travado_nesta_rodada: set[str] = set()

        for cand, _, _ in ativos_abertos:
            proporcao = (
                cand.score / soma_scores
                if soma_scores > ZERO
                else ONE / Decimal(len(ativos_abertos))
            )
            bruto = restante * proporcao
            cap_ind = folga_ativo_restante[cand.ticker]
            if bruto >= cap_ind:
                desejado = cap_ind
                limitado_teto[cand.ticker] = True
                travado_nesta_rodada.add(cand.ticker)
            else:
                desejado = bruto
            desejado_por_ticker[cand.ticker] = desejado
            desejado_por_setor[cand.setor_besst] += desejado

        # 2) Se vários ativos compartilham o mesmo setor, rateia o teto setorial proporcionalmente
        progresso = ZERO
        proximos_abertos: list[tuple[CandidatoScore, AvaliacaoAtivo, Decimal]] = []

        for cand, av, folga_orig in ativos_abertos:
            desejado = desejado_por_ticker[cand.ticker]
            total_setor = desejado_por_setor[cand.setor_besst]
            cap_setor = folga_setor_restante[cand.setor_besst]
            if total_setor > cap_setor and total_setor > ZERO:
                concedido = desejado * (cap_setor / total_setor)
                limitado_teto[cand.ticker] = True
                travado_nesta_rodada.add(cand.ticker)
            else:
                concedido = desejado

            alocado_brl[cand.ticker] += concedido
            folga_ativo_restante[cand.ticker] -= concedido
            progresso += concedido

            if cand.ticker not in travado_nesta_rodada:
                proximos_abertos.append((cand, av, folga_orig))

        for setor, total_setor in desejado_por_setor.items():
            consumo_setor = min(total_setor, folga_setor_restante[setor])
            folga_setor_restante[setor] -= consumo_setor

        restante -= progresso
        if progresso <= ZERO or len(proximos_abertos) == len(ativos_abertos):
            break
        ativos_abertos = proximos_abertos

    # Conversão para lotes unitários inteiros (ações) + troco para Caixa Selic
    itens: list[ItemAporte] = []
    total_em_acoes = ZERO
    for cand, av, _ in selecionados:
        assert av.valuation is not None
        preco = av.valuation.preco_atual
        qtd = int(alocado_brl[cand.ticker] // preco)
        if qtd <= 0:
            continue
        valor_efetivo = quantize_6(Decimal(qtd) * preco)
        total_em_acoes += valor_efetivo
        itens.append(
            ItemAporte(
                ticker=cand.ticker,
                setor_besst=cand.setor_besst,
                preco_atual=preco,
                quantidade_comprar=qtd,
                valor_alocado=valor_efetivo,
                score=cand.score,
                limitado_por_teto=limitado_teto[cand.ticker],
            )
        )

    valor_caixa_selic = quantize_6(valor_disp - total_em_acoes)
    destino_selic_total = len(itens) == 0

    if destino_selic_total:
        motivo = (
            "Valor disponível insuficiente para adquirir 1 ação dos ativos selecionados "
            "dentro dos tetos; direcionado ao Caixa de Oportunidade (Tesouro Selic)."
        )
    else:
        tickers_str = ", ".join(f"{it.ticker} ({it.quantidade_comprar} un.)" for it in itens)
        motivo = f"Aporte alocado em: {tickers_str}."
        if valor_caixa_selic > ZERO:
            motivo += f" Saldo residual de R$ {valor_caixa_selic} direcionado ao Caixa Selic."

    return PlanoAporte(
        valor_disponivel=valor_disp,
        destino_selic_total=destino_selic_total,
        itens=tuple(itens),
        valor_em_acoes=quantize_6(total_em_acoes),
        valor_caixa_selic=valor_caixa_selic,
        meses_descobertos=meses_descobertos,
        scores=todos_scores,
        motivo=motivo,
    )
