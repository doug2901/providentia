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
    ItemSugestaoCarteira,
    ParametrosGlobais,
    PlanoAporte,
    PosicaoCarteira,
    ProventoEvento,
    SetorBESST,
    SugestaoCarteira12Meses,
    quantize_6,
)

PESO_MS = Decimal("0.60")
PESO_GAP = Decimal("0.40")
BONUS_COBERTURA = Decimal("0.30")
BONUS_ANCORA_MENSAL = Decimal("0.25")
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
        multiplicador = ONE + BONUS_COBERTURA * cobertura
        if meses_descobertos and len(set(meses_hab)) == 12:
            multiplicador += BONUS_ANCORA_MENSAL
        score = quantize_6(base * multiplicador)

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

    # RN-33 e RN-35: No máximo N ativos no mês (padrão 2), reservando 1 vaga para cobertura
    # de meses descobertos enquanto a carteira não cobrir os 12 meses.
    selecionados = list(elegiveis_com_folga[: params.max_ativos_aporte_mes])
    if (
        meses_descobertos
        and selecionados
        and all(cand.cobertura == ZERO for cand, _, _ in selecionados)
    ):
        melhor_cobertura = next(
            (item for item in elegiveis_com_folga if item[0].cobertura > ZERO),
            None,
        )
        if melhor_cobertura is not None:
            selecionados[-1] = melhor_cobertura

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


def _chave_emissor(ticker: str, cnpj_por_ticker: Mapping[str, str | None]) -> str:
    cnpj = cnpj_por_ticker.get(ticker)
    if cnpj:
        digitos = "".join(ch for ch in cnpj if ch.isdigit())
        if len(digitos) >= 8:
            return digitos[:8]
    return ticker[:4]


def sugerir_carteira_12_meses(
    avaliacoes: Sequence[AvaliacaoAtivo],
    meses_habituais_por_ticker: Mapping[str, Sequence[int]],
    params: ParametrosGlobais,
    *,
    estatais_tickers: set[str] | None = None,
    cnpj_por_ticker: Mapping[str, str | None] | None = None,
    max_ativos: int = 8,
    max_por_setor: int = 2,
) -> SugestaoCarteira12Meses:
    """RN-34 e RN-35: Seleciona carteira BESST 100% privada cobrindo os 12 meses."""
    estatais = estatais_tickers or set()
    cnpjs = cnpj_por_ticker or {}

    elegiveis: list[tuple[AvaliacaoAtivo, tuple[int, ...], int]] = []
    for av in avaliacoes:
        if av.ticker in estatais:
            continue
        if av.valuation is None or av.qualidade.quarentena or not av.qualidade.elegivel_camada1:
            continue
        if av.estado not in (EstadoAtivo.APROVADO_APORTE, EstadoAtivo.AGUARDAR_PRECO):
            continue
        prioridade_estado = 0 if av.estado == EstadoAtivo.APROVADO_APORTE else 1
        meses_hab = tuple(sorted(set(meses_habituais_por_ticker.get(av.ticker, ()))))
        elegiveis.append((av, meses_hab, prioridade_estado))

    if not elegiveis:
        return SugestaoCarteira12Meses(
            itens=(),
            meses_cobertos=(),
            meses_descobertos=tuple(range(1, 13)),
            tem_ancora_mensal=False,
            peso_reserva_selic=quantize_6(ONE),
        )

    escolhidos: list[tuple[AvaliacaoAtivo, tuple[int, ...], str]] = []
    emissores_usados: set[str] = set()
    contagem_setor: dict[SetorBESST, int] = defaultdict(int)
    meses_cobertos: set[int] = set()

    def _ms(av: AvaliacaoAtivo) -> Decimal:
        assert av.valuation is not None
        return av.valuation.margem_seguranca

    # 1) Escolhe 1 âncora mensal (12 meses habituais), priorizando APROVADO_APORTE e maior MS
    ancoras = [
        item for item in elegiveis if len(item[1]) == 12
    ]
    ancoras.sort(key=lambda item: (item[2], -_ms(item[0]), item[0].ticker))
    if ancoras:
        av_anc, m_anc, _ = ancoras[0]
        escolhidos.append((av_anc, m_anc, "Âncora Mensal (12/12)"))
        emissores_usados.add(_chave_emissor(av_anc.ticker, cnpjs))
        contagem_setor[av_anc.setor_besst] += 1
        meses_cobertos.update(m_anc)

    # 2) Seleção gulosa: prioriza cobrir meses faltantes, novos setores BESST, APROVADO_APORTE e MS
    while len(escolhidos) < max_ativos:
        restantes = [
            item
            for item in elegiveis
            if _chave_emissor(item[0].ticker, cnpjs) not in emissores_usados
            and contagem_setor[item[0].setor_besst] < max_por_setor
        ]
        if not restantes:
            break

        faltantes = set(range(1, 13)) - meses_cobertos
        if faltantes:
            restantes.sort(
                key=lambda item: (
                    -len(set(item[1]) & faltantes),
                    item[2],
                    1 if contagem_setor[item[0].setor_besst] > 0 else 0,
                    -_ms(item[0]),
                    item[0].ticker,
                )
            )
            av_sel, m_sel, prio = restantes[0]
            if not (set(m_sel) & faltantes):
                faltantes = set()

        if not faltantes:
            # Depois dos 12 meses cobertos, prioriza APROVADO_APORTE e diversificação setorial
            restantes.sort(
                key=lambda item: (
                    item[2],
                    1 if contagem_setor[item[0].setor_besst] > 0 else 0,
                    -len(item[1]),
                    -_ms(item[0]),
                    item[0].ticker,
                )
            )
            av_sel, m_sel, prio = restantes[0]

        papel = "Aprovado p/ Compra Agora" if prio == 0 else "Aguardar Preço-Teto"
        escolhidos.append((av_sel, m_sel, papel))
        emissores_usados.add(_chave_emissor(av_sel.ticker, cnpjs))
        contagem_setor[av_sel.setor_besst] += 1
        meses_cobertos.update(m_sel)

    # 3) Pesos equilibrados somando 1.000000 e respeitando teto individual (<= peso_max_ativo)
    qtd = len(escolhidos)
    peso_base = quantize_6(min(params.peso_max_ativo, ONE / Decimal(qtd)))
    pesos = [peso_base for _ in range(qtd)]
    sobra = quantize_6(ONE - sum(pesos, start=ZERO))
    if sobra > ZERO:
        for i in range(qtd):
            folga = params.peso_max_ativo - pesos[i]
            if folga <= ZERO:
                continue
            adicao = min(sobra, folga)
            pesos[i] = quantize_6(pesos[i] + adicao)
            sobra = quantize_6(sobra - adicao)
            if sobra <= ZERO:
                break

    itens = tuple(
        ItemSugestaoCarteira(
            ticker=av.ticker,
            setor_besst=av.setor_besst,
            estado=av.estado,
            preco_atual=av.valuation.preco_atual,
            preco_teto=av.valuation.preco_teto,
            margem_seguranca=av.valuation.margem_seguranca,
            meses_habituais=meses_hab,
            peso_sugerido=peso,
            papel=papel,
        )
        for (av, meses_hab, papel), peso in zip(escolhidos, pesos, strict=True)
        if av.valuation is not None
    )
    cobertos_tuple = tuple(sorted(meses_cobertos))
    descobertos_tuple = tuple(m for m in range(1, 13) if m not in meses_cobertos)
    tem_ancora = any(len(it.meses_habituais) == 12 for it in itens)
    peso_reserva_selic = quantize_6(
        max(ZERO, ONE - sum((it.peso_sugerido for it in itens), start=ZERO))
    )
    return SugestaoCarteira12Meses(
        itens=itens,
        meses_cobertos=cobertos_tuple,
        meses_descobertos=descobertos_tuple,
        tem_ancora_mensal=tem_ancora,
        peso_reserva_selic=peso_reserva_selic,
    )
