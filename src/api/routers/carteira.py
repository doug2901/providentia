"""Endpoints do livro de lançamentos e resumo derivado da carteira."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response, status

from src.api.schemas import (
    LancamentoCreateRequest,
    LancamentoResponse,
    PosicaoCarteiraResponse,
    ResumoCarteiraResponse,
)
from src.repository.ativos_repo import obter_ativo_por_ticker
from src.repository.carteira_repo import (
    TipoEventoCarteira,
    criar_lancamento,
    deletar_lancamento,
    listar_lancamentos,
)
from src.services.motor_service import obter_resumo_carteira

router = APIRouter(prefix="/api/v1/carteira", tags=["Carteira"])

EVENTOS_CAIXA = {
    TipoEventoCarteira.APORTE_CAIXA,
    TipoEventoCarteira.RESGATE_CAIXA,
    TipoEventoCarteira.RENDIMENTO_SELIC,
}


@router.get("/resumo", response_model=ResumoCarteiraResponse)
def get_resumo_carteira(
    data_referencia: Annotated[date | None, Query()] = None,
) -> ResumoCarteiraResponse:
    resumo = obter_resumo_carteira(data_ref=data_referencia)
    return ResumoCarteiraResponse(
        data_referencia=resumo.data_referencia,
        posicoes=[
            PosicaoCarteiraResponse(
                ticker=pos.ticker,
                setor_besst=pos.setor_besst,
                quantidade=pos.quantidade,
                preco_atual=pos.preco_atual,
                valor_atual=pos.valor_atual,
                peso_alvo=pos.peso_alvo,
            )
            for pos in resumo.posicoes
        ],
        patrimonio_acoes=resumo.patrimonio_acoes,
        saldo_caixa_selic=resumo.saldo_caixa_selic,
        patrimonio_total=resumo.patrimonio_total,
        dividendos_mes_anterior=resumo.dividendos_mes_anterior,
        pesos_por_ativo=resumo.pesos_por_ativo,
        pesos_por_setor=resumo.pesos_por_setor,
        alertas_concentracao=list(resumo.alertas_concentracao),
    )


@router.get("/lancamentos", response_model=list[LancamentoResponse])
def get_lancamentos(
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> list[LancamentoResponse]:
    return [
        LancamentoResponse(
            id=lanc.id,
            ticker=lanc.ticker,
            data_evento=lanc.data_evento,
            tipo_evento=lanc.tipo_evento,
            quantidade=lanc.quantidade,
            preco_unitario=lanc.preco_unitario,
            valor_total=lanc.valor_total,
            fator_evento=lanc.fator_evento,
            observacao=lanc.observacao,
            criado_em=lanc.criado_em,
        )
        for lanc in listar_lancamentos(limit=limit, offset=offset)
    ]


@router.post(
    "/lancamentos",
    response_model=LancamentoResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_lancamento(payload: LancamentoCreateRequest) -> LancamentoResponse:
    ativo_id: int | None = None
    if payload.tipo_evento in EVENTOS_CAIXA:
        if payload.ticker is not None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Evento '{payload.tipo_evento.value}' não deve informar ticker.",
            )
    else:
        if not payload.ticker:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Evento '{payload.tipo_evento.value}' exige informar ticker.",
            )
        ativo = obter_ativo_por_ticker(payload.ticker)
        if ativo is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Ativo '{payload.ticker.upper()}' não encontrado.",
            )
        ativo_id = ativo.id

    lanc = criar_lancamento(
        data_evento=payload.data_evento,
        tipo_evento=payload.tipo_evento,
        ativo_id=ativo_id,
        quantidade=payload.quantidade,
        preco_unitario=payload.preco_unitario,
        valor_total=payload.valor_total,
        fator_evento=payload.fator_evento,
        observacao=payload.observacao,
    )
    return LancamentoResponse(
        id=lanc.id,
        ticker=lanc.ticker,
        data_evento=lanc.data_evento,
        tipo_evento=lanc.tipo_evento,
        quantidade=lanc.quantidade,
        preco_unitario=lanc.preco_unitario,
        valor_total=lanc.valor_total,
        fator_evento=lanc.fator_evento,
        observacao=lanc.observacao,
        criado_em=lanc.criado_em,
    )


@router.delete("/lancamentos/{lancamento_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_lancamento(lancamento_id: int) -> Response:
    removido = deletar_lancamento(lancamento_id)
    if not removido:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Lançamento {lancamento_id} não encontrado.",
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
