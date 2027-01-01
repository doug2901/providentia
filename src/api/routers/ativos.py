"""Endpoints de ativos BESST, análise completa (Estágios 1 e 2) e auditoria trimestral."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status

from src.api.schemas import (
    AnaliseCompletaResponse,
    AtivoCreateRequest,
    AtivoRadarResponse,
    AtivoUpdateRequest,
    AuditoriaCreateRequest,
    AuditoriaResponse,
    DetalheAnoValuationResponse,
    MotivoResponse,
    QualidadeResponse,
    ValuationResponse,
)
from src.repository.ativos_repo import (
    atualizar_ativo,
    criar_ativo,
    listar_auditorias,
    obter_ativo_por_ticker,
    registrar_auditoria,
)
from src.services.motor_service import avaliar_ativo_por_ticker, listar_radar_ativos

router = APIRouter(prefix="/api/v1/ativos", tags=["Ativos & Motor"])


@router.get("", response_model=list[AtivoRadarResponse])
def get_ativos(
    apenas_monitorados: Annotated[bool, Query()] = True,
    incluir_estatais: Annotated[bool, Query()] = True,
    data_referencia: Annotated[date | None, Query()] = None,
) -> list[AtivoRadarResponse]:
    pares = listar_radar_ativos(
        data_ref=data_referencia,
        apenas_monitorados=apenas_monitorados,
        incluir_estatais=incluir_estatais,
    )
    return [
        AtivoRadarResponse(
            ticker=ativo.ticker,
            cnpj=ativo.cnpj,
            nome=ativo.nome,
            setor_besst=ativo.setor_besst,
            subsegmento=ativo.subsegmento,
            tipo_acao=ativo.tipo_acao,
            tag_along=ativo.tag_along,
            peso_alvo=ativo.peso_alvo,
            eh_estatal=ativo.eh_estatal,
            ativo_monitorado=ativo.ativo_monitorado,
            tese_ativa=ativo.tese_ativa,
            data_ultima_auditoria_manual=ativo.data_ultima_auditoria_manual,
            dias_sem_auditoria=avaliacao.qualidade.dias_sem_auditoria,
            estado=avaliacao.estado,
            preco_atual=avaliacao.valuation.preco_atual if avaliacao.valuation else None,
            preco_teto=avaliacao.valuation.preco_teto if avaliacao.valuation else None,
            dpa_proj=avaliacao.valuation.dpa_proj if avaliacao.valuation else None,
            yield_alvo=avaliacao.valuation.yield_alvo if avaliacao.valuation else None,
            margem_seguranca=(
                avaliacao.valuation.margem_seguranca if avaliacao.valuation else None
            ),
        )
        for ativo, avaliacao in pares
    ]


@router.post("", response_model=AtivoRadarResponse, status_code=status.HTTP_201_CREATED)
def post_ativo(payload: AtivoCreateRequest) -> AtivoRadarResponse:
    ativo = criar_ativo(
        ticker=payload.ticker,
        nome=payload.nome,
        setor_besst=payload.setor_besst,
        tipo_acao=payload.tipo_acao,
        tag_along=payload.tag_along,
        peso_alvo=payload.peso_alvo,
        cnpj=payload.cnpj,
        subsegmento=payload.subsegmento,
        eh_estatal=payload.eh_estatal,
        ativo_monitorado=payload.ativo_monitorado,
    )
    resultado = avaliar_ativo_por_ticker(ativo.ticker)
    assert resultado is not None
    ativo_db, avaliacao = resultado
    return AtivoRadarResponse(
        ticker=ativo_db.ticker,
        cnpj=ativo_db.cnpj,
        nome=ativo_db.nome,
        setor_besst=ativo_db.setor_besst,
        subsegmento=ativo_db.subsegmento,
        tipo_acao=ativo_db.tipo_acao,
        tag_along=ativo_db.tag_along,
        peso_alvo=ativo_db.peso_alvo,
        eh_estatal=ativo_db.eh_estatal,
        ativo_monitorado=ativo_db.ativo_monitorado,
        tese_ativa=ativo_db.tese_ativa,
        data_ultima_auditoria_manual=ativo_db.data_ultima_auditoria_manual,
        dias_sem_auditoria=avaliacao.qualidade.dias_sem_auditoria,
        estado=avaliacao.estado,
        preco_atual=avaliacao.valuation.preco_atual if avaliacao.valuation else None,
        preco_teto=avaliacao.valuation.preco_teto if avaliacao.valuation else None,
        dpa_proj=avaliacao.valuation.dpa_proj if avaliacao.valuation else None,
        yield_alvo=avaliacao.valuation.yield_alvo if avaliacao.valuation else None,
        margem_seguranca=avaliacao.valuation.margem_seguranca if avaliacao.valuation else None,
    )


@router.patch("/{ticker}", response_model=AtivoRadarResponse)
def patch_ativo(ticker: str, payload: AtivoUpdateRequest) -> AtivoRadarResponse:
    atualizado = atualizar_ativo(
        ticker,
        peso_alvo=payload.peso_alvo,
        subsegmento=payload.subsegmento,
        tag_along=payload.tag_along,
        eh_estatal=payload.eh_estatal,
        ativo_monitorado=payload.ativo_monitorado,
        cnpj=payload.cnpj,
    )
    if atualizado is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Ativo '{ticker.upper()}' não encontrado.",
        )
    resultado = avaliar_ativo_por_ticker(atualizado.ticker)
    assert resultado is not None
    ativo_db, avaliacao = resultado
    return AtivoRadarResponse(
        ticker=ativo_db.ticker,
        cnpj=ativo_db.cnpj,
        nome=ativo_db.nome,
        setor_besst=ativo_db.setor_besst,
        subsegmento=ativo_db.subsegmento,
        tipo_acao=ativo_db.tipo_acao,
        tag_along=ativo_db.tag_along,
        peso_alvo=ativo_db.peso_alvo,
        eh_estatal=ativo_db.eh_estatal,
        ativo_monitorado=ativo_db.ativo_monitorado,
        tese_ativa=ativo_db.tese_ativa,
        data_ultima_auditoria_manual=ativo_db.data_ultima_auditoria_manual,
        dias_sem_auditoria=avaliacao.qualidade.dias_sem_auditoria,
        estado=avaliacao.estado,
        preco_atual=avaliacao.valuation.preco_atual if avaliacao.valuation else None,
        preco_teto=avaliacao.valuation.preco_teto if avaliacao.valuation else None,
        dpa_proj=avaliacao.valuation.dpa_proj if avaliacao.valuation else None,
        yield_alvo=avaliacao.valuation.yield_alvo if avaliacao.valuation else None,
        margem_seguranca=avaliacao.valuation.margem_seguranca if avaliacao.valuation else None,
    )


@router.get("/{ticker}/analise", response_model=AnaliseCompletaResponse)
def get_analise_ativo(
    ticker: str,
    salvar_snapshot: Annotated[bool, Query()] = False,
    data_referencia: Annotated[date | None, Query()] = None,
) -> AnaliseCompletaResponse:
    resultado = avaliar_ativo_por_ticker(
        ticker=ticker,
        data_ref=data_referencia,
        persistir_snapshot=salvar_snapshot,
    )
    if resultado is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Ativo '{ticker.upper()}' não encontrado.",
        )
    ativo, av = resultado
    val_resp: ValuationResponse | None = None
    if av.valuation is not None:
        val = av.valuation
        val_resp = ValuationResponse(
            dpa_base=val.dpa_base,
            dpa_proj=val.dpa_proj,
            yield_alvo=val.yield_alvo,
            preco_teto=val.preco_teto,
            preco_atual=val.preco_atual,
            margem_seguranca=val.margem_seguranca,
            q1=val.q1,
            q3=val.q3,
            limite_superior_iqr=val.limite_superior_iqr,
            trava_lpa_aplicada=val.trava_lpa_aplicada,
            serie_anual=[
                DetalheAnoValuationResponse(
                    ano=det.ano,
                    bruto_recorrente=det.bruto_recorrente,
                    liquido_antes_teto=det.liquido_antes_teto,
                    liquido_pos_payout=det.liquido_pos_payout,
                    liquido_pos_iqr=det.liquido_pos_iqr,
                    cortado_payout=det.cortado_payout,
                    cortado_iqr=det.cortado_iqr,
                )
                for det in val.serie_anual
            ],
        )

    return AnaliseCompletaResponse(
        ticker=ativo.ticker,
        nome=ativo.nome,
        setor_besst=ativo.setor_besst,
        eh_estatal=ativo.eh_estatal,
        estado=av.estado,
        qualidade=QualidadeResponse(
            elegivel_camada1=av.qualidade.elegivel_camada1,
            sinal_verde_setor=av.qualidade.sinal_verde_setor,
            quarentena=av.qualidade.quarentena,
            bloqueado_revisao=av.qualidade.bloqueado_revisao,
            dados_ausentes=av.qualidade.dados_ausentes,
            dias_sem_auditoria=av.qualidade.dias_sem_auditoria,
        ),
        valuation=val_resp,
        motivos=[
            MotivoResponse(regra=m.regra, nivel=m.nivel, descricao=m.descricao)
            for m in av.motivos
        ],
    )


@router.get("/{ticker}/auditorias", response_model=list[AuditoriaResponse])
def get_auditorias_ativo(ticker: str) -> list[AuditoriaResponse]:
    ativo = obter_ativo_por_ticker(ticker)
    if ativo is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Ativo '{ticker.upper()}' não encontrado.",
        )
    return [
        AuditoriaResponse(
            id=aud.id,
            ativo_id=aud.ativo_id,
            data_auditoria=aud.data_auditoria,
            tese_ativa=aud.tese_ativa,
            flags_quarentena=aud.flags_quarentena,
            override_metricas=aud.override_metricas,
            observacoes=aud.observacoes,
            criado_em=aud.criado_em,
        )
        for aud in listar_auditorias(ativo.id)
    ]


@router.post(
    "/{ticker}/auditorias",
    response_model=AuditoriaResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_auditoria_ativo(ticker: str, payload: AuditoriaCreateRequest) -> AuditoriaResponse:
    ativo = obter_ativo_por_ticker(ticker)
    if ativo is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Ativo '{ticker.upper()}' não encontrado.",
        )
    aud = registrar_auditoria(
        ativo_id=ativo.id,
        data_auditoria=payload.data_auditoria or date.today(),
        tese_ativa=payload.tese_ativa,
        flags_quarentena=payload.flags_quarentena.model_dump(),
        override_metricas=payload.override_metricas,
        observacoes=payload.observacoes,
    )
    return AuditoriaResponse(
        id=aud.id,
        ativo_id=aud.ativo_id,
        data_auditoria=aud.data_auditoria,
        tese_ativa=aud.tese_ativa,
        flags_quarentena=aud.flags_quarentena,
        override_metricas=aud.override_metricas,
        observacoes=aud.observacoes,
        criado_em=aud.criado_em,
    )
