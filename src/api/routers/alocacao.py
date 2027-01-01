"""Endpoint de simulação de aporte mensal (Estágio 3)."""

from __future__ import annotations

from fastapi import APIRouter

from src.api.schemas import (
    CandidatoScoreResponse,
    ItemAporteResponse,
    PlanoAporteResponse,
    SimulacaoAporteRequest,
)
from src.services.motor_service import executar_simulacao_aporte

router = APIRouter(prefix="/api/v1/alocacao", tags=["Alocação Mensal"])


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
