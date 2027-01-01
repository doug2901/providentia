"""Repositório de ativos, cotações, balanços, indicadores, auditorias e snapshots."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from psycopg.types.json import Jsonb

from src.domain.models import (
    AtivoDados,
    AvaliacaoAtivo,
    BalancoAnual,
    FlagsQuarentena,
    IndicadorTrimestral,
    ProventoEvento,
    SetorBESST,
    TendenciaPDD,
    TipoAcao,
    TipoProvento,
)
from src.repository.connection import get_connection


@dataclass(frozen=True, slots=True)
class AtivoRecord:
    id: int
    ticker: str
    cnpj: str | None
    nome: str
    setor_besst: SetorBESST
    subsegmento: str | None
    tipo_acao: TipoAcao
    tag_along: Decimal
    peso_alvo: Decimal
    eh_estatal: bool
    ativo_monitorado: bool
    tese_ativa: bool
    data_ultima_auditoria_manual: date | None
    notas_auditoria: str | None
    criado_em: datetime
    atualizado_em: datetime


@dataclass(frozen=True, slots=True)
class CotacaoRecord:
    ativo_id: int
    data_pregao: date
    preco_fechamento: Decimal
    adtv_21d: Decimal
    fonte: str
    coletado_em: datetime


@dataclass(frozen=True, slots=True)
class AuditoriaRecord:
    id: int
    ativo_id: int
    data_auditoria: date
    tese_ativa: bool
    flags_quarentena: dict[str, bool]
    override_metricas: dict[str, Any]
    observacoes: str | None
    criado_em: datetime


def _row_to_ativo(row: dict[str, Any]) -> AtivoRecord:
    return AtivoRecord(
        id=row["id"],
        ticker=row["ticker"],
        cnpj=row["cnpj"],
        nome=row["nome"],
        setor_besst=SetorBESST(row["setor_besst"]),
        subsegmento=row["subsegmento"],
        tipo_acao=TipoAcao(row["tipo_acao"]),
        tag_along=row["tag_along"],
        peso_alvo=row["peso_alvo"],
        eh_estatal=bool(row.get("eh_estatal", False)),
        ativo_monitorado=row["ativo_monitorado"],
        tese_ativa=row["tese_ativa"],
        data_ultima_auditoria_manual=row["data_ultima_auditoria_manual"],
        notas_auditoria=row["notas_auditoria"],
        criado_em=row["criado_em"],
        atualizado_em=row["atualizado_em"],
    )


def listar_ativos(
    apenas_monitorados: bool = True,
    *,
    incluir_estatais: bool = True,
) -> list[AtivoRecord]:
    sql = """
        SELECT id, ticker, cnpj, nome, setor_besst, subsegmento, tipo_acao,
               tag_along, peso_alvo, eh_estatal, ativo_monitorado, tese_ativa,
               data_ultima_auditoria_manual, notas_auditoria, criado_em, atualizado_em
        FROM ativo
        WHERE (%(apenas_monitorados)s = FALSE OR ativo_monitorado = TRUE)
          AND (%(incluir_estatais)s = TRUE OR eh_estatal = FALSE)
        ORDER BY eh_estatal, setor_besst, ticker
    """
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            sql,
            {
                "apenas_monitorados": apenas_monitorados,
                "incluir_estatais": incluir_estatais,
            },
        )
        rows = cur.fetchall()
    return [_row_to_ativo(row) for row in rows]


def obter_ativo_por_ticker(ticker: str) -> AtivoRecord | None:
    sql = """
        SELECT id, ticker, cnpj, nome, setor_besst, subsegmento, tipo_acao,
               tag_along, peso_alvo, eh_estatal, ativo_monitorado, tese_ativa,
               data_ultima_auditoria_manual, notas_auditoria, criado_em, atualizado_em
        FROM ativo
        WHERE ticker = UPPER(BTRIM(%(ticker)s))
    """
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(sql, {"ticker": ticker})
        row = cur.fetchone()
    return _row_to_ativo(row) if row is not None else None


def criar_ativo(
    ticker: str,
    nome: str,
    setor_besst: SetorBESST,
    tipo_acao: TipoAcao,
    tag_along: Decimal,
    peso_alvo: Decimal = Decimal("0"),
    cnpj: str | None = None,
    subsegmento: str | None = None,
    eh_estatal: bool = False,
    ativo_monitorado: bool = True,
) -> AtivoRecord:
    sql = """
        INSERT INTO ativo (
            ticker, cnpj, nome, setor_besst, subsegmento, tipo_acao,
            tag_along, peso_alvo, eh_estatal, ativo_monitorado
        )
        VALUES (
            UPPER(BTRIM(%(ticker)s)), %(cnpj)s, %(nome)s, %(setor_besst)s, %(subsegmento)s,
            %(tipo_acao)s, %(tag_along)s, %(peso_alvo)s, %(eh_estatal)s, %(ativo_monitorado)s
        )
        RETURNING id, ticker, cnpj, nome, setor_besst, subsegmento, tipo_acao,
                  tag_along, peso_alvo, eh_estatal, ativo_monitorado, tese_ativa,
                  data_ultima_auditoria_manual, notas_auditoria, criado_em, atualizado_em
    """
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            sql,
            {
                "ticker": ticker,
                "cnpj": cnpj,
                "nome": nome,
                "setor_besst": setor_besst.value,
                "subsegmento": subsegmento,
                "tipo_acao": tipo_acao.value,
                "tag_along": tag_along,
                "peso_alvo": peso_alvo,
                "eh_estatal": eh_estatal,
                "ativo_monitorado": ativo_monitorado,
            },
        )
        row = cur.fetchone()
        conn.commit()
    assert row is not None
    return _row_to_ativo(row)


def upsert_ativo_catalogo(
    *,
    ticker: str,
    cnpj: str | None,
    nome: str,
    setor_besst: SetorBESST,
    subsegmento: str | None,
    tipo_acao: TipoAcao,
    tag_along: Decimal,
    eh_estatal: bool,
) -> AtivoRecord:
    """Upsert idempotente do catálogo B3 preservando peso_alvo e auditorias do usuário."""
    sql = """
        INSERT INTO ativo (
            ticker, cnpj, nome, setor_besst, subsegmento, tipo_acao,
            tag_along, peso_alvo, eh_estatal, ativo_monitorado
        )
        VALUES (
            UPPER(BTRIM(%(ticker)s)), %(cnpj)s, %(nome)s, %(setor_besst)s, %(subsegmento)s,
            %(tipo_acao)s, %(tag_along)s, 0, %(eh_estatal)s, TRUE
        )
        ON CONFLICT (ticker) DO UPDATE SET
            cnpj = COALESCE(EXCLUDED.cnpj, ativo.cnpj),
            nome = EXCLUDED.nome,
            setor_besst = EXCLUDED.setor_besst,
            subsegmento = COALESCE(EXCLUDED.subsegmento, ativo.subsegmento),
            tipo_acao = EXCLUDED.tipo_acao,
            tag_along = EXCLUDED.tag_along,
            eh_estatal = EXCLUDED.eh_estatal,
            atualizado_em = now()
        RETURNING id, ticker, cnpj, nome, setor_besst, subsegmento, tipo_acao,
                  tag_along, peso_alvo, eh_estatal, ativo_monitorado, tese_ativa,
                  data_ultima_auditoria_manual, notas_auditoria, criado_em, atualizado_em
    """
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            sql,
            {
                "ticker": ticker,
                "cnpj": cnpj,
                "nome": nome,
                "setor_besst": setor_besst.value,
                "subsegmento": subsegmento,
                "tipo_acao": tipo_acao.value,
                "tag_along": tag_along,
                "eh_estatal": eh_estatal,
            },
        )
        row = cur.fetchone()
        conn.commit()
    assert row is not None
    return _row_to_ativo(row)


def atualizar_ativo(
    ticker: str,
    *,
    peso_alvo: Decimal | None = None,
    subsegmento: str | None = None,
    tag_along: Decimal | None = None,
    eh_estatal: bool | None = None,
    ativo_monitorado: bool | None = None,
    cnpj: str | None = None,
) -> AtivoRecord | None:
    sql = """
        UPDATE ativo
        SET peso_alvo = COALESCE(%(peso_alvo)s, peso_alvo),
            subsegmento = COALESCE(%(subsegmento)s, subsegmento),
            tag_along = COALESCE(%(tag_along)s, tag_along),
            eh_estatal = COALESCE(%(eh_estatal)s, eh_estatal),
            ativo_monitorado = COALESCE(%(ativo_monitorado)s, ativo_monitorado),
            cnpj = COALESCE(%(cnpj)s, cnpj),
            atualizado_em = now()
        WHERE ticker = UPPER(BTRIM(%(ticker)s))
        RETURNING id, ticker, cnpj, nome, setor_besst, subsegmento, tipo_acao,
                  tag_along, peso_alvo, eh_estatal, ativo_monitorado, tese_ativa,
                  data_ultima_auditoria_manual, notas_auditoria, criado_em, atualizado_em
    """
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            sql,
            {
                "ticker": ticker,
                "peso_alvo": peso_alvo,
                "subsegmento": subsegmento,
                "tag_along": tag_along,
                "eh_estatal": eh_estatal,
                "ativo_monitorado": ativo_monitorado,
                "cnpj": cnpj,
            },
        )
        row = cur.fetchone()
        conn.commit()
    return _row_to_ativo(row) if row is not None else None


def deletar_ativo_por_ticker(ticker: str) -> bool:
    sql = "DELETE FROM ativo WHERE ticker = UPPER(BTRIM(%(ticker)s))"
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(sql, {"ticker": ticker})
        deleted = cur.rowcount > 0
        conn.commit()
    return deleted


def upsert_cotacao(
    ativo_id: int,
    data_pregao: date,
    preco_fechamento: Decimal,
    adtv_21d: Decimal,
    fonte: str,
) -> None:
    sql = """
        INSERT INTO mercado_cotacao_diaria (
            ativo_id, data_pregao, preco_fechamento, adtv_21d, fonte
        )
        VALUES (%(ativo_id)s, %(data_pregao)s, %(preco_fechamento)s, %(adtv_21d)s, %(fonte)s)
        ON CONFLICT (ativo_id, data_pregao) DO UPDATE SET
            preco_fechamento = EXCLUDED.preco_fechamento,
            adtv_21d = EXCLUDED.adtv_21d,
            fonte = EXCLUDED.fonte,
            coletado_em = now()
    """
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            sql,
            {
                "ativo_id": ativo_id,
                "data_pregao": data_pregao,
                "preco_fechamento": preco_fechamento,
                "adtv_21d": adtv_21d,
                "fonte": fonte,
            },
        )
        conn.commit()


def obter_ultima_cotacao(ativo_id: int) -> CotacaoRecord | None:
    sql = """
        SELECT ativo_id, data_pregao, preco_fechamento, adtv_21d, fonte, coletado_em
        FROM mercado_cotacao_diaria
        WHERE ativo_id = %(ativo_id)s
        ORDER BY data_pregao DESC
        LIMIT 1
    """
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(sql, {"ativo_id": ativo_id})
        row = cur.fetchone()
    if row is None:
        return None
    return CotacaoRecord(
        ativo_id=row["ativo_id"],
        data_pregao=row["data_pregao"],
        preco_fechamento=row["preco_fechamento"],
        adtv_21d=row["adtv_21d"],
        fonte=row["fonte"],
        coletado_em=row["coletado_em"],
    )


def upsert_balanco_anual(
    ativo_id: int,
    ano_fiscal: int,
    lucro_liquido_recorrente: Decimal | None,
    lpa_recorrente: Decimal | None,
    proventos_brutos_totais: Decimal | None,
    acoes_totais: Decimal | None,
    fonte: str,
) -> None:
    sql = """
        INSERT INTO balanco_anual (
            ativo_id, ano_fiscal, lucro_liquido_recorrente, lpa_recorrente,
            proventos_brutos_totais, acoes_totais, fonte
        )
        VALUES (
            %(ativo_id)s, %(ano_fiscal)s, %(lucro_liquido_recorrente)s, %(lpa_recorrente)s,
            %(proventos_brutos_totais)s, %(acoes_totais)s, %(fonte)s
        )
        ON CONFLICT (ativo_id, ano_fiscal) DO UPDATE SET
            lucro_liquido_recorrente = COALESCE(
                EXCLUDED.lucro_liquido_recorrente, balanco_anual.lucro_liquido_recorrente
            ),
            lpa_recorrente = COALESCE(EXCLUDED.lpa_recorrente, balanco_anual.lpa_recorrente),
            proventos_brutos_totais = COALESCE(
                EXCLUDED.proventos_brutos_totais, balanco_anual.proventos_brutos_totais
            ),
            acoes_totais = COALESCE(EXCLUDED.acoes_totais, balanco_anual.acoes_totais),
            fonte = EXCLUDED.fonte,
            coletado_em = now()
    """
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            sql,
            {
                "ativo_id": ativo_id,
                "ano_fiscal": ano_fiscal,
                "lucro_liquido_recorrente": lucro_liquido_recorrente,
                "lpa_recorrente": lpa_recorrente,
                "proventos_brutos_totais": proventos_brutos_totais,
                "acoes_totais": acoes_totais,
                "fonte": fonte,
            },
        )
        conn.commit()


def upsert_indicador_trimestral(
    ativo_id: int,
    indicador: IndicadorTrimestral,
    data_referencia: date,
    fonte_map: dict[str, str] | None = None,
) -> None:
    sql = """
        INSERT INTO indicador_trimestral (
            ativo_id, ano, trimestre, data_referencia,
            lpa_12m, roe, p_vp, p_vp_media_5a, divida_liquida_ebitda,
            margem_ebitda, capex_receita, fcl_12m, proventos_pagos_12m,
            indice_basileia, inadimplencia_90d, pdd_sobre_carteira, pdd_tendencia,
            prazo_medio_concessao_anos, dividendo_financiado_divida,
            indice_perdas_distribuicao, reajuste_tarifario_regular, aderente_universalizacao,
            indice_combinado, sinistralidade, crescimento_real_premios,
            arpu, churn, fonte_map
        )
        VALUES (
            %(ativo_id)s, %(ano)s, %(trimestre)s, %(data_referencia)s,
            %(lpa_12m)s, %(roe)s, %(p_vp)s, %(p_vp_media_5a)s, %(divida_liquida_ebitda)s,
            %(margem_ebitda)s, %(capex_receita)s, %(fcl_12m)s, %(proventos_pagos_12m)s,
            %(indice_basileia)s, %(inadimplencia_90d)s, %(pdd_sobre_carteira)s, %(pdd_tendencia)s,
            %(prazo_medio_concessao_anos)s, %(dividendo_financiado_divida)s,
            %(indice_perdas_distribuicao)s, %(reajuste_tarifario_regular)s,
            %(aderente_universalizacao)s,
            %(indice_combinado)s, %(sinistralidade)s, %(crescimento_real_premios)s,
            %(arpu)s, %(churn)s, %(fonte_map)s
        )
        ON CONFLICT (ativo_id, ano, trimestre) DO UPDATE SET
            data_referencia = EXCLUDED.data_referencia,
            lpa_12m = COALESCE(EXCLUDED.lpa_12m, indicador_trimestral.lpa_12m),
            roe = COALESCE(EXCLUDED.roe, indicador_trimestral.roe),
            p_vp = COALESCE(EXCLUDED.p_vp, indicador_trimestral.p_vp),
            p_vp_media_5a = COALESCE(EXCLUDED.p_vp_media_5a, indicador_trimestral.p_vp_media_5a),
            divida_liquida_ebitda = COALESCE(
                EXCLUDED.divida_liquida_ebitda, indicador_trimestral.divida_liquida_ebitda
            ),
            margem_ebitda = COALESCE(EXCLUDED.margem_ebitda, indicador_trimestral.margem_ebitda),
            capex_receita = COALESCE(EXCLUDED.capex_receita, indicador_trimestral.capex_receita),
            fcl_12m = COALESCE(EXCLUDED.fcl_12m, indicador_trimestral.fcl_12m),
            proventos_pagos_12m = COALESCE(
                EXCLUDED.proventos_pagos_12m, indicador_trimestral.proventos_pagos_12m
            ),
            indice_basileia = COALESCE(
                EXCLUDED.indice_basileia, indicador_trimestral.indice_basileia
            ),
            inadimplencia_90d = COALESCE(
                EXCLUDED.inadimplencia_90d, indicador_trimestral.inadimplencia_90d
            ),
            pdd_sobre_carteira = COALESCE(
                EXCLUDED.pdd_sobre_carteira, indicador_trimestral.pdd_sobre_carteira
            ),
            pdd_tendencia = COALESCE(EXCLUDED.pdd_tendencia, indicador_trimestral.pdd_tendencia),
            prazo_medio_concessao_anos = COALESCE(
                EXCLUDED.prazo_medio_concessao_anos,
                indicador_trimestral.prazo_medio_concessao_anos
            ),
            dividendo_financiado_divida = COALESCE(
                EXCLUDED.dividendo_financiado_divida,
                indicador_trimestral.dividendo_financiado_divida
            ),
            indice_perdas_distribuicao = COALESCE(
                EXCLUDED.indice_perdas_distribuicao,
                indicador_trimestral.indice_perdas_distribuicao
            ),
            reajuste_tarifario_regular = COALESCE(
                EXCLUDED.reajuste_tarifario_regular,
                indicador_trimestral.reajuste_tarifario_regular
            ),
            aderente_universalizacao = COALESCE(
                EXCLUDED.aderente_universalizacao,
                indicador_trimestral.aderente_universalizacao
            ),
            indice_combinado = COALESCE(
                EXCLUDED.indice_combinado, indicador_trimestral.indice_combinado
            ),
            sinistralidade = COALESCE(
                EXCLUDED.sinistralidade, indicador_trimestral.sinistralidade
            ),
            crescimento_real_premios = COALESCE(
                EXCLUDED.crescimento_real_premios, indicador_trimestral.crescimento_real_premios
            ),
            arpu = COALESCE(EXCLUDED.arpu, indicador_trimestral.arpu),
            churn = COALESCE(EXCLUDED.churn, indicador_trimestral.churn),
            fonte_map = indicador_trimestral.fonte_map || EXCLUDED.fonte_map,
            coletado_em = now()
    """
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            sql,
            {
                "ativo_id": ativo_id,
                "ano": indicador.ano,
                "trimestre": indicador.trimestre,
                "data_referencia": data_referencia,
                "lpa_12m": indicador.lpa_12m,
                "roe": indicador.roe,
                "p_vp": indicador.p_vp,
                "p_vp_media_5a": indicador.p_vp_media_5a,
                "divida_liquida_ebitda": indicador.divida_liquida_ebitda,
                "margem_ebitda": indicador.margem_ebitda,
                "capex_receita": indicador.capex_receita,
                "fcl_12m": indicador.fcl_12m,
                "proventos_pagos_12m": indicador.proventos_pagos_12m,
                "indice_basileia": indicador.indice_basileia,
                "inadimplencia_90d": indicador.inadimplencia_90d,
                "pdd_sobre_carteira": indicador.pdd_sobre_carteira,
                "pdd_tendencia": (
                    indicador.pdd_tendencia.value if indicador.pdd_tendencia else None
                ),
                "prazo_medio_concessao_anos": indicador.prazo_medio_concessao_anos,
                "dividendo_financiado_divida": indicador.dividendo_financiado_divida,
                "indice_perdas_distribuicao": indicador.indice_perdas_distribuicao,
                "reajuste_tarifario_regular": indicador.reajuste_tarifario_regular,
                "aderente_universalizacao": indicador.aderente_universalizacao,
                "indice_combinado": indicador.indice_combinado,
                "sinistralidade": indicador.sinistralidade,
                "crescimento_real_premios": indicador.crescimento_real_premios,
                "arpu": indicador.arpu,
                "churn": indicador.churn,
                "fonte_map": Jsonb(fonte_map or {}),
            },
        )
        conn.commit()


def registrar_auditoria(
    ativo_id: int,
    data_auditoria: date,
    tese_ativa: bool,
    flags_quarentena: dict[str, bool],
    override_metricas: dict[str, Any],
    observacoes: str | None = None,
) -> AuditoriaRecord:
    """Registra revisão trimestral (RN-26) e atualiza o ativo na mesma transação."""
    insert_sql = """
        INSERT INTO auditoria_manual (
            ativo_id, data_auditoria, tese_ativa, flags_quarentena, override_metricas, observacoes
        )
        VALUES (
            %(ativo_id)s, %(data_auditoria)s, %(tese_ativa)s,
            %(flags_quarentena)s, %(override_metricas)s, %(observacoes)s
        )
        RETURNING id, ativo_id, data_auditoria, tese_ativa,
                  flags_quarentena, override_metricas, observacoes, criado_em
    """
    update_ativo_sql = """
        UPDATE ativo
        SET data_ultima_auditoria_manual = %(data_auditoria)s,
            tese_ativa = %(tese_ativa)s,
            notas_auditoria = COALESCE(%(observacoes)s, notas_auditoria),
            atualizado_em = now()
        WHERE id = %(ativo_id)s
    """
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            insert_sql,
            {
                "ativo_id": ativo_id,
                "data_auditoria": data_auditoria,
                "tese_ativa": tese_ativa,
                "flags_quarentena": Jsonb(flags_quarentena),
                "override_metricas": Jsonb(override_metricas),
                "observacoes": observacoes,
            },
        )
        row = cur.fetchone()
        cur.execute(
            update_ativo_sql,
            {
                "ativo_id": ativo_id,
                "data_auditoria": data_auditoria,
                "tese_ativa": tese_ativa,
                "observacoes": observacoes,
            },
        )
        conn.commit()
    assert row is not None
    return AuditoriaRecord(
        id=row["id"],
        ativo_id=row["ativo_id"],
        data_auditoria=row["data_auditoria"],
        tese_ativa=row["tese_ativa"],
        flags_quarentena=dict(row["flags_quarentena"] or {}),
        override_metricas=dict(row["override_metricas"] or {}),
        observacoes=row["observacoes"],
        criado_em=row["criado_em"],
    )


def listar_auditorias(ativo_id: int) -> list[AuditoriaRecord]:
    sql = """
        SELECT id, ativo_id, data_auditoria, tese_ativa,
               flags_quarentena, override_metricas, observacoes, criado_em
        FROM auditoria_manual
        WHERE ativo_id = %(ativo_id)s
        ORDER BY data_auditoria DESC, id DESC
    """
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(sql, {"ativo_id": ativo_id})
        rows = cur.fetchall()
    return [
        AuditoriaRecord(
            id=row["id"],
            ativo_id=row["ativo_id"],
            data_auditoria=row["data_auditoria"],
            tese_ativa=row["tese_ativa"],
            flags_quarentena=dict(row["flags_quarentena"] or {}),
            override_metricas=dict(row["override_metricas"] or {}),
            observacoes=row["observacoes"],
            criado_em=row["criado_em"],
        )
        for row in rows
    ]


def _aplicar_overrides(
    indicador: IndicadorTrimestral,
    overrides: dict[str, Any],
) -> IndicadorTrimestral:
    if not overrides:
        return indicador
    campos_decimal = {
        "lpa_12m",
        "roe",
        "p_vp",
        "p_vp_media_5a",
        "divida_liquida_ebitda",
        "margem_ebitda",
        "capex_receita",
        "fcl_12m",
        "proventos_pagos_12m",
        "indice_basileia",
        "inadimplencia_90d",
        "pdd_sobre_carteira",
        "prazo_medio_concessao_anos",
        "indice_perdas_distribuicao",
        "indice_combinado",
        "sinistralidade",
        "crescimento_real_premios",
        "arpu",
        "churn",
    }
    campos_bool = {
        "dividendo_financiado_divida",
        "reajuste_tarifario_regular",
        "aderente_universalizacao",
    }
    alteracoes: dict[str, Any] = {}
    for chave, valor in overrides.items():
        if valor is None:
            continue
        if chave in campos_decimal:
            alteracoes[chave] = Decimal(str(valor))
        elif chave in campos_bool:
            alteracoes[chave] = bool(valor)
        elif chave == "pdd_tendencia":
            alteracoes[chave] = TendenciaPDD(str(valor))
    return replace(indicador, **alteracoes) if alteracoes else indicador


def carregar_ativo_dados(
    ativo: AtivoRecord,
    *,
    em_carteira: bool = False,
) -> AtivoDados:
    """Monta o agregado ``AtivoDados`` completo em Decimal a partir do PostgreSQL."""
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT preco_fechamento, adtv_21d
            FROM mercado_cotacao_diaria
            WHERE ativo_id = %(ativo_id)s
            ORDER BY data_pregao DESC
            LIMIT 1
            """,
            {"ativo_id": ativo.id},
        )
        cot = cur.fetchone()

        cur.execute(
            """
            SELECT ano_fiscal, lucro_liquido_recorrente, lpa_recorrente,
                   proventos_brutos_totais, acoes_totais
            FROM balanco_anual
            WHERE ativo_id = %(ativo_id)s
            ORDER BY ano_fiscal DESC
            """,
            {"ativo_id": ativo.id},
        )
        balancos = tuple(
            BalancoAnual(
                ano_fiscal=row["ano_fiscal"],
                lucro_liquido_recorrente=row["lucro_liquido_recorrente"],
                lpa_recorrente=row["lpa_recorrente"],
                proventos_brutos_totais=row["proventos_brutos_totais"],
                acoes_totais=row["acoes_totais"],
            )
            for row in cur.fetchall()
        )

        cur.execute(
            """
            SELECT ano, trimestre, lpa_12m, roe, p_vp, p_vp_media_5a,
                   divida_liquida_ebitda, margem_ebitda, capex_receita,
                   fcl_12m, proventos_pagos_12m, indice_basileia,
                   inadimplencia_90d, pdd_sobre_carteira, pdd_tendencia,
                   prazo_medio_concessao_anos, dividendo_financiado_divida,
                   indice_perdas_distribuicao, reajuste_tarifario_regular,
                   aderente_universalizacao, indice_combinado, sinistralidade,
                   crescimento_real_premios, arpu, churn
            FROM indicador_trimestral
            WHERE ativo_id = %(ativo_id)s
            ORDER BY ano DESC, trimestre DESC
            """,
            {"ativo_id": ativo.id},
        )
        indicadores_list = [
            IndicadorTrimestral(
                ano=row["ano"],
                trimestre=row["trimestre"],
                lpa_12m=row["lpa_12m"],
                roe=row["roe"],
                p_vp=row["p_vp"],
                p_vp_media_5a=row["p_vp_media_5a"],
                divida_liquida_ebitda=row["divida_liquida_ebitda"],
                margem_ebitda=row["margem_ebitda"],
                capex_receita=row["capex_receita"],
                fcl_12m=row["fcl_12m"],
                proventos_pagos_12m=row["proventos_pagos_12m"],
                indice_basileia=row["indice_basileia"],
                inadimplencia_90d=row["inadimplencia_90d"],
                pdd_sobre_carteira=row["pdd_sobre_carteira"],
                pdd_tendencia=(
                    TendenciaPDD(row["pdd_tendencia"]) if row["pdd_tendencia"] else None
                ),
                prazo_medio_concessao_anos=row["prazo_medio_concessao_anos"],
                dividendo_financiado_divida=row["dividendo_financiado_divida"],
                indice_perdas_distribuicao=row["indice_perdas_distribuicao"],
                reajuste_tarifario_regular=row["reajuste_tarifario_regular"],
                aderente_universalizacao=row["aderente_universalizacao"],
                indice_combinado=row["indice_combinado"],
                sinistralidade=row["sinistralidade"],
                crescimento_real_premios=row["crescimento_real_premios"],
                arpu=row["arpu"],
                churn=row["churn"],
            )
            for row in cur.fetchall()
        ]

        cur.execute(
            """
            SELECT tipo, data_com, data_pagamento, valor_bruto_ajustado, eh_extraordinario
            FROM provento
            WHERE ativo_id = %(ativo_id)s
            ORDER BY data_pagamento DESC
            """,
            {"ativo_id": ativo.id},
        )
        proventos = tuple(
            ProventoEvento(
                tipo=TipoProvento(row["tipo"]),
                data_com=row["data_com"],
                data_pagamento=row["data_pagamento"],
                valor_bruto_ajustado=row["valor_bruto_ajustado"],
                eh_extraordinario=row["eh_extraordinario"],
            )
            for row in cur.fetchall()
        )

        cur.execute(
            """
            SELECT flags_quarentena, override_metricas
            FROM auditoria_manual
            WHERE ativo_id = %(ativo_id)s
            ORDER BY data_auditoria DESC, id DESC
            LIMIT 1
            """,
            {"ativo_id": ativo.id},
        )
        aud = cur.fetchone()

    flags_dict: dict[str, Any] = dict(aud["flags_quarentena"] or {}) if aud else {}
    overrides: dict[str, Any] = dict(aud["override_metricas"] or {}) if aud else {}

    if indicadores_list and overrides:
        indicadores_list[0] = _aplicar_overrides(indicadores_list[0], overrides)

    flags = FlagsQuarentena(
        salto_abrupto_inadimplencia=bool(flags_dict.get("salto_abrupto_inadimplencia", False)),
        concessao_sem_plano_renovacao=bool(
            flags_dict.get("concessao_sem_plano_renovacao", False)
        ),
        dividendo_via_aumento_divida=bool(flags_dict.get("dividendo_via_aumento_divida", False)),
        intervencao_politica_tarifa=bool(flags_dict.get("intervencao_politica_tarifa", False)),
        risco_caducidade_contrato=bool(flags_dict.get("risco_caducidade_contrato", False)),
        perda_canal_exclusivo=bool(flags_dict.get("perda_canal_exclusivo", False)),
        fato_relevante_destrutivo=bool(flags_dict.get("fato_relevante_destrutivo", False)),
    )

    return AtivoDados(
        ticker=ativo.ticker,
        nome=ativo.nome,
        setor_besst=ativo.setor_besst,
        tipo_acao=ativo.tipo_acao,
        tag_along=ativo.tag_along,
        peso_alvo=ativo.peso_alvo,
        subsegmento=ativo.subsegmento,
        eh_estatal=ativo.eh_estatal,
        em_carteira=em_carteira,
        tese_ativa=ativo.tese_ativa,
        data_ultima_auditoria_manual=ativo.data_ultima_auditoria_manual,
        preco_atual=cot["preco_fechamento"] if cot else None,
        adtv_21d=cot["adtv_21d"] if cot else None,
        balancos_anuais=balancos,
        indicadores_trimestrais=tuple(indicadores_list),
        proventos=proventos,
        flags_quarentena=flags,
    )


def salvar_snapshot_avaliacao(
    ativo_id: int,
    data_referencia: date,
    avaliacao: AvaliacaoAtivo,
) -> None:
    sql = """
        INSERT INTO snapshot_avaliacao (
            ativo_id, data_referencia, estado, dpa_proj, yield_alvo,
            preco_teto, preco_atual, margem_seguranca, motivos
        )
        VALUES (
            %(ativo_id)s, %(data_referencia)s, %(estado)s, %(dpa_proj)s, %(yield_alvo)s,
            %(preco_teto)s, %(preco_atual)s, %(margem_seguranca)s, %(motivos)s
        )
    """
    val = avaliacao.valuation
    motivos_json = [
        {"regra": m.regra, "nivel": m.nivel.value, "descricao": m.descricao}
        for m in avaliacao.motivos
    ]
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            sql,
            {
                "ativo_id": ativo_id,
                "data_referencia": data_referencia,
                "estado": avaliacao.estado.value,
                "dpa_proj": val.dpa_proj if val else None,
                "yield_alvo": val.yield_alvo if val else None,
                "preco_teto": val.preco_teto if val else None,
                "preco_atual": val.preco_atual if val else None,
                "margem_seguranca": val.margem_seguranca if val else None,
                "motivos": Jsonb(motivos_json),
            },
        )
        conn.commit()
