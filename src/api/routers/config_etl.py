"""Endpoints de configurações globais, macro NTN-B e operação do ETL."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, status

from src.api.schemas import (
    ConfiguracaoResponse,
    ConfiguracaoUpdateRequest,
    EtlExecucaoResponse,
    EtlExecutarRequest,
    EtlExecutarResponse,
    MacroNTNBResponse,
    MacroNTNBUpdateRequest,
)
from src.etl.runner import executar_job_etl
from src.repository.config_repo import (
    atualizar_configuracao,
    listar_configuracoes,
    obter_ultima_ntnb,
    upsert_ntnb,
)
from src.repository.etl_repo import listar_execucoes_etl

router = APIRouter(prefix="/api/v1", tags=["Configurações & ETL"])


@router.get("/configuracoes", response_model=list[ConfiguracaoResponse])
def get_configuracoes() -> list[ConfiguracaoResponse]:
    return [
        ConfiguracaoResponse(
            chave=item.chave,
            valor_numerico=item.valor_numerico,
            valor_texto=item.valor_texto,
            descricao=item.descricao,
            atualizado_em=item.atualizado_em,
        )
        for item in listar_configuracoes()
    ]


@router.put("/configuracoes/{chave}", response_model=ConfiguracaoResponse)
def put_configuracao(chave: str, payload: ConfiguracaoUpdateRequest) -> ConfiguracaoResponse:
    if payload.valor_numerico is None and payload.valor_texto is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Informe valor_numerico ou valor_texto.",
        )
    atualizado = atualizar_configuracao(
        chave=chave,
        valor_numerico=payload.valor_numerico,
        valor_texto=payload.valor_texto,
    )
    if atualizado is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Configuração '{chave}' não encontrada.",
        )
    return ConfiguracaoResponse(
        chave=atualizado.chave,
        valor_numerico=atualizado.valor_numerico,
        valor_texto=atualizado.valor_texto,
        descricao=atualizado.descricao,
        atualizado_em=atualizado.atualizado_em,
    )


@router.get("/macro/ntnb", response_model=MacroNTNBResponse | None)
def get_macro_ntnb() -> MacroNTNBResponse | None:
    macro = obter_ultima_ntnb()
    if macro is None:
        return None
    return MacroNTNBResponse(
        data_referencia=macro.data_referencia,
        titulo=macro.titulo,
        taxa_real_anual=macro.taxa_real_anual,
        fonte=macro.fonte,
        coletado_em=macro.coletado_em,
    )


@router.put("/macro/ntnb", response_model=MacroNTNBResponse)
def put_macro_ntnb(payload: MacroNTNBUpdateRequest) -> MacroNTNBResponse:
    macro = upsert_ntnb(
        data_referencia=payload.data_referencia,
        titulo=payload.titulo,
        taxa_real_anual=payload.taxa_real_anual,
        fonte=payload.fonte,
    )
    return MacroNTNBResponse(
        data_referencia=macro.data_referencia,
        titulo=macro.titulo,
        taxa_real_anual=macro.taxa_real_anual,
        fonte=macro.fonte,
        coletado_em=macro.coletado_em,
    )


@router.post("/etl/executar", response_model=EtlExecutarResponse)
def post_etl_executar(payload: EtlExecutarRequest) -> EtlExecutarResponse:
    resultados = executar_job_etl(payload.job)
    total_registros = sum(r.registros_afetados for r in resultados)
    statuses = {r.status for r in resultados}

    if statuses == {"SUCESSO"}:
        status_final = "SUCESSO"
    elif statuses == {"ERRO"}:
        status_final = "ERRO"
    else:
        status_final = "PARCIAL"

    if payload.job == "health" and status_final == "ERRO":
        detalhe = "; ".join(resultados[0].erros)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"PostgreSQL indisponível: {detalhe}",
        )

    resumo_partes = [f"{r.job_nome}={r.status}({r.registros_afetados})" for r in resultados]
    return EtlExecutarResponse(
        job=payload.job,
        status=status_final,
        registros_afetados=total_registros,
        mensagem=f"Execução '{payload.job}' concluída: {', '.join(resumo_partes)}.",
    )


@router.get("/etl/status", response_model=list[EtlExecucaoResponse])
def get_etl_status(limit: int = Query(default=20, ge=1, le=100)) -> list[EtlExecucaoResponse]:
    return [
        EtlExecucaoResponse(
            id=execucao.id,
            job_nome=execucao.job_nome,
            fonte=execucao.fonte,
            iniciado_em=execucao.iniciado_em,
            finalizado_em=execucao.finalizado_em,
            status=execucao.status,
            registros_afetados=execucao.registros_afetados,
            erro_detalhe=execucao.erro_detalhe,
        )
        for execucao in listar_execucoes_etl(limit=limit)
    ]
