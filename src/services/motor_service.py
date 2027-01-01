"""Orquestração entre repositórios SQL puros e motor de domínio (Estágios 1, 2 e 3)."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from src.domain.alocador import (
    identificar_meses_descobertos,
    mapear_meses_habituais,
    simular_aporte,
    sugerir_carteira_12_meses,
)
from src.domain.models import (
    ZERO,
    AvaliacaoAtivo,
    PlanoAporte,
    PosicaoCarteira,
    ProventoEvento,
    SetorBESST,
    SugestaoCarteira12Meses,
    quantize_6,
)
from src.domain.valuation import avaliar_ativo
from src.repository.ativos_repo import (
    AtivoRecord,
    atualizar_ativo,
    carregar_ativo_dados,
    listar_ativos,
    obter_ativo_por_ticker,
    salvar_snapshot_avaliacao,
)
from src.repository.carteira_repo import (
    calcular_dividendos_mes_anterior,
    calcular_posicoes_atuais,
    calcular_saldo_caixa_selic,
)
from src.repository.config_repo import carregar_parametros_globais, obter_ultima_ntnb
from src.repository.proventos_repo import listar_proventos


@dataclass(frozen=True, slots=True)
class ItemCalendarioAtivo:
    ticker: str
    nome: str
    setor_besst: SetorBESST
    em_carteira: bool
    meses_habituais: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class CalendarioDividendos:
    ano_referencia: int
    itens: tuple[ItemCalendarioAtivo, ...]
    meses_cobertos_carteira: tuple[int, ...]
    meses_descobertos_carteira: tuple[int, ...]
    tem_ancora_mensal: bool


@dataclass(frozen=True, slots=True)
class ResumoCarteira:
    data_referencia: date
    posicoes: tuple[PosicaoCarteira, ...]
    patrimonio_acoes: Decimal
    saldo_caixa_selic: Decimal
    patrimonio_total: Decimal
    dividendos_mes_anterior: Decimal
    pesos_por_ativo: dict[str, Decimal]
    pesos_por_setor: dict[str, Decimal]
    alertas_concentracao: tuple[str, ...]


def _obter_taxa_ntnb() -> Decimal:
    macro = obter_ultima_ntnb()
    return macro.taxa_real_anual if macro is not None else ZERO


def _data_ref_ou_hoje(data_ref: date | None) -> date:
    return data_ref if data_ref is not None else date.today()


def avaliar_ativo_por_ticker(
    ticker: str,
    data_ref: date | None = None,
    persistir_snapshot: bool = False,
) -> tuple[AtivoRecord, AvaliacaoAtivo] | None:
    ativo = obter_ativo_por_ticker(ticker)
    if ativo is None:
        return None
    ref = _data_ref_ou_hoje(data_ref)
    params = carregar_parametros_globais()
    taxa_ntnb = _obter_taxa_ntnb()
    posicoes = calcular_posicoes_atuais()
    tickers_carteira = {pos.ticker for pos in posicoes}

    dados = carregar_ativo_dados(ativo, em_carteira=ativo.ticker in tickers_carteira)
    avaliacao = avaliar_ativo(ativo=dados, taxa_ntnb=taxa_ntnb, params=params, data_ref=ref)
    if persistir_snapshot:
        salvar_snapshot_avaliacao(ativo_id=ativo.id, data_referencia=ref, avaliacao=avaliacao)
    return ativo, avaliacao


def listar_radar_ativos(
    data_ref: date | None = None,
    apenas_monitorados: bool = True,
    incluir_estatais: bool = True,
) -> list[tuple[AtivoRecord, AvaliacaoAtivo]]:
    ref = _data_ref_ou_hoje(data_ref)
    params = carregar_parametros_globais()
    taxa_ntnb = _obter_taxa_ntnb()
    posicoes = calcular_posicoes_atuais()
    tickers_carteira = {pos.ticker for pos in posicoes}

    resultado: list[tuple[AtivoRecord, AvaliacaoAtivo]] = []
    for ativo in listar_ativos(
        apenas_monitorados=apenas_monitorados,
        incluir_estatais=incluir_estatais,
    ):
        dados = carregar_ativo_dados(ativo, em_carteira=ativo.ticker in tickers_carteira)
        avaliacao = avaliar_ativo(ativo=dados, taxa_ntnb=taxa_ntnb, params=params, data_ref=ref)
        resultado.append((ativo, avaliacao))
    return resultado


def _agrupar_proventos_dominio_por_ticker() -> dict[str, list[ProventoEvento]]:
    agrupado: dict[str, list[ProventoEvento]] = defaultdict(list)
    for prov in listar_proventos():
        agrupado[prov.ticker].append(
            ProventoEvento(
                tipo=prov.tipo,
                data_com=prov.data_com,
                data_pagamento=prov.data_pagamento,
                valor_bruto_ajustado=prov.valor_bruto_ajustado,
                eh_extraordinario=prov.eh_extraordinario,
            )
        )
    return agrupado


def gerar_calendario_dividendos(data_ref: date | None = None) -> CalendarioDividendos:
    ref = _data_ref_ou_hoje(data_ref)
    params = carregar_parametros_globais()
    ativos = listar_ativos(apenas_monitorados=True)
    posicoes = calcular_posicoes_atuais()
    tickers_carteira = {pos.ticker for pos in posicoes}
    provs_por_ticker = _agrupar_proventos_dominio_por_ticker()

    meses_por_ticker: dict[str, tuple[int, ...]] = {}
    itens: list[ItemCalendarioAtivo] = []
    tem_ancora_mensal = False

    for ativo in ativos:
        meses_hab = mapear_meses_habituais(provs_por_ticker.get(ativo.ticker, ()), ref.year)
        meses_por_ticker[ativo.ticker] = meses_hab
        em_carteira = ativo.ticker in tickers_carteira
        if em_carteira and len(meses_hab) == 12:
            tem_ancora_mensal = True
        itens.append(
            ItemCalendarioAtivo(
                ticker=ativo.ticker,
                nome=ativo.nome,
                setor_besst=ativo.setor_besst,
                em_carteira=em_carteira,
                meses_habituais=meses_hab,
            )
        )

    meses_descobertos = identificar_meses_descobertos(
        posicoes=posicoes,
        meses_habituais_por_ticker=meses_por_ticker,
        piso_mensal_dividendos=params.piso_mensal_dividendos,
    )
    meses_cobertos = tuple(mes for mes in range(1, 13) if mes not in set(meses_descobertos))
    return CalendarioDividendos(
        ano_referencia=ref.year,
        itens=tuple(itens),
        meses_cobertos_carteira=meses_cobertos,
        meses_descobertos_carteira=meses_descobertos,
        tem_ancora_mensal=tem_ancora_mensal,
    )


def obter_resumo_carteira(data_ref: date | None = None) -> ResumoCarteira:
    ref = _data_ref_ou_hoje(data_ref)
    params = carregar_parametros_globais()
    posicoes = tuple(calcular_posicoes_atuais())
    saldo_caixa = calcular_saldo_caixa_selic()
    dividendos_mes_ant = calcular_dividendos_mes_anterior(ref)

    patrimonio_acoes = quantize_6(sum((pos.valor_atual for pos in posicoes), start=ZERO))
    patrimonio_total = quantize_6(patrimonio_acoes + saldo_caixa)

    pesos_por_ativo: dict[str, Decimal] = {}
    valores_por_setor: dict[str, Decimal] = defaultdict(lambda: ZERO)
    for pos in posicoes:
        valores_por_setor[pos.setor_besst.value] += pos.valor_atual
        pesos_por_ativo[pos.ticker] = (
            quantize_6(pos.valor_atual / patrimonio_acoes) if patrimonio_acoes > ZERO else ZERO
        )

    pesos_por_setor: dict[str, Decimal] = {
        setor: quantize_6(valor / patrimonio_acoes) if patrimonio_acoes > ZERO else ZERO
        for setor, valor in sorted(valores_por_setor.items())
    }

    alertas: list[str] = []
    for ticker, peso in sorted(pesos_por_ativo.items()):
        if peso > params.peso_max_ativo:
            alertas.append(
                f"Ativo {ticker} ({peso * 100:.2f}%) acima do teto de "
                f"{params.peso_max_ativo * 100:.2f}% (RN-27)."
            )
    for setor, peso in sorted(pesos_por_setor.items()):
        if peso > params.peso_max_setor:
            alertas.append(
                f"Setor {setor} ({peso * 100:.2f}%) acima do teto de "
                f"{params.peso_max_setor * 100:.2f}% (RN-27)."
            )

    return ResumoCarteira(
        data_referencia=ref,
        posicoes=posicoes,
        patrimonio_acoes=patrimonio_acoes,
        saldo_caixa_selic=saldo_caixa,
        patrimonio_total=patrimonio_total,
        dividendos_mes_anterior=dividendos_mes_ant,
        pesos_por_ativo=pesos_por_ativo,
        pesos_por_setor=pesos_por_setor,
        alertas_concentracao=tuple(alertas),
    )


def executar_simulacao_aporte(
    aporte_novo: Decimal,
    somar_dividendos_mes_anterior: bool = True,
    usar_caixa_selic: bool = False,
    data_ref: date | None = None,
) -> PlanoAporte:
    ref = _data_ref_ou_hoje(data_ref)
    params = carregar_parametros_globais()
    posicoes = calcular_posicoes_atuais()
    tickers_carteira = {pos.ticker for pos in posicoes}
    taxa_ntnb = _obter_taxa_ntnb()

    valor_disponivel = max(ZERO, aporte_novo)
    if somar_dividendos_mes_anterior:
        valor_disponivel += max(ZERO, calcular_dividendos_mes_anterior(ref))
    if usar_caixa_selic:
        valor_disponivel += max(ZERO, calcular_saldo_caixa_selic())

    provs_por_ticker = _agrupar_proventos_dominio_por_ticker()
    avaliacoes: list[AvaliacaoAtivo] = []
    pesos_alvo: dict[str, Decimal] = {}
    meses_por_ticker: dict[str, tuple[int, ...]] = {}

    for ativo in listar_ativos(apenas_monitorados=True):
        dados = carregar_ativo_dados(ativo, em_carteira=ativo.ticker in tickers_carteira)
        avaliacoes.append(
            avaliar_ativo(ativo=dados, taxa_ntnb=taxa_ntnb, params=params, data_ref=ref)
        )
        pesos_alvo[ativo.ticker] = ativo.peso_alvo
        meses_por_ticker[ativo.ticker] = mapear_meses_habituais(
            provs_por_ticker.get(ativo.ticker, ()), ref.year
        )

    return simular_aporte(
        valor_disponivel=valor_disponivel,
        avaliacoes=avaliacoes,
        posicoes=posicoes,
        pesos_alvo=pesos_alvo,
        meses_habituais_por_ticker=meses_por_ticker,
        params=params,
    )


def obter_sugestao_carteira_12m(data_ref: date | None = None) -> SugestaoCarteira12Meses:
    ref = _data_ref_ou_hoje(data_ref)
    params = carregar_parametros_globais()
    taxa_ntnb = _obter_taxa_ntnb()
    posicoes = calcular_posicoes_atuais()
    tickers_carteira = {pos.ticker for pos in posicoes}
    provs_por_ticker = _agrupar_proventos_dominio_por_ticker()

    ativos = listar_ativos(apenas_monitorados=True, incluir_estatais=True)
    avaliacoes: list[AvaliacaoAtivo] = []
    estatais: set[str] = set()
    cnpjs: dict[str, str | None] = {}
    meses_por_ticker: dict[str, tuple[int, ...]] = {}

    for ativo in ativos:
        if ativo.eh_estatal:
            estatais.add(ativo.ticker)
        cnpjs[ativo.ticker] = ativo.cnpj
        dados = carregar_ativo_dados(ativo, em_carteira=ativo.ticker in tickers_carteira)
        avaliacoes.append(
            avaliar_ativo(ativo=dados, taxa_ntnb=taxa_ntnb, params=params, data_ref=ref)
        )
        meses_por_ticker[ativo.ticker] = mapear_meses_habituais(
            provs_por_ticker.get(ativo.ticker, ()), ref.year
        )

    return sugerir_carteira_12_meses(
        avaliacoes=avaliacoes,
        meses_habituais_por_ticker=meses_por_ticker,
        params=params,
        estatais_tickers=estatais,
        cnpj_por_ticker=cnpjs,
    )


def aplicar_pesos_sugeridos(data_ref: date | None = None) -> SugestaoCarteira12Meses:
    sugestao = obter_sugestao_carteira_12m(data_ref=data_ref)
    if not sugestao.itens:
        return sugestao

    pesos_novos = {item.ticker: item.peso_sugerido for item in sugestao.itens}
    for ativo in listar_ativos(apenas_monitorados=False, incluir_estatais=True):
        novo_peso = pesos_novos.get(ativo.ticker, ZERO)
        if ativo.peso_alvo != novo_peso:
            atualizar_ativo(ativo.ticker, peso_alvo=novo_peso)
    return sugestao
