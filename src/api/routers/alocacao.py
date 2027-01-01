"""Endpoints de simulação de aporte mensal e carteira 12m sugerida (Estágio 3)."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query

from src.api.schemas import (
    CandidatoScoreResponse,
    ItemAporteResponse,
    ItemSugestaoCarteiraResponse,
    PlanoAporteResponse,
    SimulacaoAporteRequest,
    SugestaoCarteira12MesesResponse,
)
from src.domain.models import SugestaoCarteira12Meses
from src.services.motor_service import (
    aplicar_pesos_sugeridos,
    executar_simulacao_aporte,
    obter_sugestao_carteira_12m,
)

router = APIRouter(prefix="/api/v1/alocacao", tags=["Alocação Mensal"])


def _to_sugestao_response(sug: SugestaoCarteira12Meses) -> SugestaoCarteira12MesesResponse:
    return SugestaoCarteira12MesesResponse(
        itens=[
            ItemSugestaoCarteiraResponse(
                ticker=it.ticker,
                setor_besst=it.setor_besst,
                estado=it.estado,
                preco_atual=it.preco_atual,
                preco_teto=it.preco_teto,
                margem_seguranca=it.margem_seguranca,
                meses_habituais=list(it.meses_habituais),
                peso_sugerido=it.peso_sugerido,
                papel=it.papel,
            )
            for it in sug.itens
        ],
        meses_cobertos=list(sug.meses_cobertos),
        meses_descobertos=list(sug.meses_descobertos),
        tem_ancora_mensal=sug.tem_ancora_mensal,
        peso_reserva_selic=sug.peso_reserva_selic,
    )


@router.post("/simular", response_model=PlanoAporteResponse)
def post_simular_aporte(payload: SimulacaoAporteRequest) -> PlanoAporteResponse:
    plano = executar_simulacao_aporte(
        aporte_novo=payload.aporte_novo,
        somar_dividendos_mes_anterior=payload.somar_dividendos_mes_anterior,
        usar_caixa_selic=payload.usar_caixa_selic,
        data_ref=payload.data_referencia,
    )
    return PlanoAporteResponse(
        valor_disponivel=plano.valor_disponivel,
        destino_selic_total=plano.destino_selic_total,
        itens=[
            ItemAporteResponse(
                ticker=it.ticker,
                setor_besst=it.setor_besst,
                preco_atual=it.preco_atual,
                quantidade_comprar=it.quantidade_comprar,
                valor_alocado=it.valor_alocado,
                score=it.score,
                limitado_por_teto=it.limitado_por_teto,
            )
            for it in plano.itens
        ],
        valor_em_acoes=plano.valor_em_acoes,
        valor_caixa_selic=plano.valor_caixa_selic,
        meses_descobertos=list(plano.meses_descobertos),
        scores=[
            CandidatoScoreResponse(
                ticker=sc.ticker,
                setor_besst=sc.setor_besst,
                margem_seguranca=sc.margem_seguranca,
                ms_norm=sc.ms_norm,
                gap_norm=sc.gap_norm,
                cobertura=sc.cobertura,
                score=sc.score,
                meses_habituais=list(sc.meses_habituais),
            )
            for sc in plano.scores
        ],
        motivo=plano.motivo,
    )


@router.get("/sugestao-carteira-12m", response_model=SugestaoCarteira12MesesResponse)
def get_sugestao_carteira_12m(
    data_referencia: Annotated[date | None, Query()] = None,
) -> SugestaoCarteira12MesesResponse:
    return _to_sugestao_response(obter_sugestao_carteira_12m(data_ref=data_referencia))


@router.post("/aplicar-pesos-sugeridos", response_model=SugestaoCarteira12MesesResponse)
def post_aplicar_pesos_sugeridos(
    data_referencia: Annotated[date | None, Query()] = None,
) -> SugestaoCarteira12MesesResponse:
    return _to_sugestao_response(aplicar_pesos_sugeridos(data_ref=data_referencia))
