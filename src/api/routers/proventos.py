"""Endpoints de proventos históricos e calendário 12 meses (RN-06..08, RN-30..32)."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status

from src.api.schemas import (
    CalendarioDividendosResponse,
    ItemCalendarioResponse,
    ProventoResponse,
    ProventoUpdateRequest,
)
from src.domain.valuation import normalizar_provento_liquido
from src.repository.config_repo import carregar_parametros_globais
from src.repository.proventos_repo import atualizar_extraordinario, listar_proventos
from src.services.motor_service import gerar_calendario_dividendos

router = APIRouter(prefix="/api/v1", tags=["Proventos & Calendário"])


@router.get("/proventos", response_model=list[ProventoResponse])
def get_proventos(ticker: str | None = Query(default=None)) -> list[ProventoResponse]:
    params = carregar_parametros_globais()
    return [
        ProventoResponse(
            id=p.id,
            ticker=p.ticker,
            tipo=p.tipo,
            data_com=p.data_com,
            data_pagamento=p.data_pagamento,
            valor_bruto_ajustado=p.valor_bruto_ajustado,
            valor_liquido_estimado=normalizar_provento_liquido(
                valor_bruto=p.valor_bruto_ajustado,
                tipo=p.tipo,
                aliquota_ir_jcp=params.aliquota_ir_jcp,
            ),
            valor_bruto_original=p.valor_bruto_original,
            fator_ajuste=p.fator_ajuste,
            eh_extraordinario=p.eh_extraordinario,
            motivo_extraordinario=p.motivo_extraordinario,
            editado_manualmente=p.editado_manualmente,
            fonte=p.fonte,
            atualizado_em=p.atualizado_em,
        )
        for p in listar_proventos(ticker=ticker)
    ]


@router.patch("/proventos/{provento_id}", response_model=ProventoResponse)
def patch_provento(provento_id: int, payload: ProventoUpdateRequest) -> ProventoResponse:
    atualizado = atualizar_extraordinario(
        provento_id=provento_id,
        eh_extraordinario=payload.eh_extraordinario,
        motivo_extraordinario=payload.motivo_extraordinario,
    )
    if atualizado is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Provento {provento_id} não encontrado.",
        )
    params = carregar_parametros_globais()
    return ProventoResponse(
        id=atualizado.id,
        ticker=atualizado.ticker,
        tipo=atualizado.tipo,
        data_com=atualizado.data_com,
        data_pagamento=atualizado.data_pagamento,
        valor_bruto_ajustado=atualizado.valor_bruto_ajustado,
        valor_liquido_estimado=normalizar_provento_liquido(
            valor_bruto=atualizado.valor_bruto_ajustado,
            tipo=atualizado.tipo,
            aliquota_ir_jcp=params.aliquota_ir_jcp,
        ),
        valor_bruto_original=atualizado.valor_bruto_original,
        fator_ajuste=atualizado.fator_ajuste,
        eh_extraordinario=atualizado.eh_extraordinario,
        motivo_extraordinario=atualizado.motivo_extraordinario,
        editado_manualmente=atualizado.editado_manualmente,
        fonte=atualizado.fonte,
        atualizado_em=atualizado.atualizado_em,
    )


@router.get("/calendario-dividendos", response_model=CalendarioDividendosResponse)
def get_calendario_dividendos(
    data_referencia: Annotated[date | None, Query()] = None,
) -> CalendarioDividendosResponse:
    cal = gerar_calendario_dividendos(data_ref=data_referencia)
    return CalendarioDividendosResponse(
        ano_referencia=cal.ano_referencia,
        itens=[
            ItemCalendarioResponse(
                ticker=it.ticker,
                nome=it.nome,
                setor_besst=it.setor_besst,
                em_carteira=it.em_carteira,
                meses_habituais=list(it.meses_habituais),
            )
            for it in cal.itens
        ],
        meses_cobertos_carteira=list(cal.meses_cobertos_carteira),
        meses_descobertos_carteira=list(cal.meses_descobertos_carteira),
        tem_ancora_mensal=cal.tem_ancora_mensal,
    )
