"""Repositório de configurações globais e taxa NTN-B (SQL puro — ADR-002)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from src.domain.models import ParametrosGlobais
from src.repository.connection import get_connection


@dataclass(frozen=True, slots=True)
class ConfiguracaoGlobal:
    chave: str
    valor_numerico: Decimal | None
    valor_texto: str | None
    descricao: str
    atualizado_em: datetime


@dataclass(frozen=True, slots=True)
class MacroNTNB:
    data_referencia: date
    titulo: str
    taxa_real_anual: Decimal
    fonte: str
    coletado_em: datetime


def listar_configuracoes() -> list[ConfiguracaoGlobal]:
    sql = """
        SELECT chave, valor_numerico, valor_texto, descricao, atualizado_em
        FROM configuracao_global
        ORDER BY chave
    """
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(sql)
        rows = cur.fetchall()
    return [
        ConfiguracaoGlobal(
            chave=row["chave"],
            valor_numerico=row["valor_numerico"],
            valor_texto=row["valor_texto"],
            descricao=row["descricao"],
            atualizado_em=row["atualizado_em"],
        )
        for row in rows
    ]


def atualizar_configuracao(
    chave: str,
    valor_numerico: Decimal | None = None,
    valor_texto: str | None = None,
) -> ConfiguracaoGlobal | None:
    sql = """
        UPDATE configuracao_global
        SET valor_numerico = %(valor_numerico)s,
            valor_texto = %(valor_texto)s,
            atualizado_em = now()
        WHERE chave = %(chave)s
        RETURNING chave, valor_numerico, valor_texto, descricao, atualizado_em
    """
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            sql,
            {
                "chave": chave,
                "valor_numerico": valor_numerico,
                "valor_texto": valor_texto,
            },
        )
        row = cur.fetchone()
        conn.commit()
    if row is None:
        return None
    return ConfiguracaoGlobal(
        chave=row["chave"],
        valor_numerico=row["valor_numerico"],
        valor_texto=row["valor_texto"],
        descricao=row["descricao"],
        atualizado_em=row["atualizado_em"],
    )


def carregar_parametros_globais() -> ParametrosGlobais:
    mapa = {
        cfg.chave: cfg.valor_numerico
        for cfg in listar_configuracoes()
        if cfg.valor_numerico is not None
    }
    defaults = ParametrosGlobais()
    return ParametrosGlobais(
        aliquota_ir_jcp=mapa.get("aliquota_ir_jcp", defaults.aliquota_ir_jcp),
        yield_piso_barsi=mapa.get("yield_piso_barsi", defaults.yield_piso_barsi),
        spread_risco_equity=mapa.get("spread_risco_equity", defaults.spread_risco_equity),
        yield_alvo_maximo=mapa.get("yield_alvo_maximo", defaults.yield_alvo_maximo),
        adtv_minimo=mapa.get("adtv_minimo", defaults.adtv_minimo),
        tag_along_minimo=mapa.get("tag_along_minimo", defaults.tag_along_minimo),
        dias_max_auditoria=int(
            mapa.get("dias_max_auditoria", Decimal(defaults.dias_max_auditoria))
        ),
        peso_max_ativo=mapa.get("peso_max_ativo", defaults.peso_max_ativo),
        peso_max_setor=mapa.get("peso_max_setor", defaults.peso_max_setor),
        max_ativos_aporte_mes=int(
            mapa.get("max_ativos_aporte_mes", Decimal(defaults.max_ativos_aporte_mes))
        ),
        piso_mensal_dividendos=mapa.get(
            "piso_mensal_dividendos", defaults.piso_mensal_dividendos
        ),
    )


def obter_ultima_ntnb() -> MacroNTNB | None:
    sql = """
        SELECT data_referencia, titulo, taxa_real_anual, fonte, coletado_em
        FROM macro_ntnb_diaria
        ORDER BY data_referencia DESC
        LIMIT 1
    """
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(sql)
        row = cur.fetchone()
    if row is None:
        return None
    return MacroNTNB(
        data_referencia=row["data_referencia"],
        titulo=row["titulo"],
        taxa_real_anual=row["taxa_real_anual"],
        fonte=row["fonte"],
        coletado_em=row["coletado_em"],
    )


def upsert_ntnb(
    data_referencia: date,
    titulo: str,
    taxa_real_anual: Decimal,
    fonte: str,
) -> MacroNTNB:
    sql = """
        INSERT INTO macro_ntnb_diaria (data_referencia, titulo, taxa_real_anual, fonte)
        VALUES (%(data_referencia)s, %(titulo)s, %(taxa_real_anual)s, %(fonte)s)
        ON CONFLICT (data_referencia) DO UPDATE SET
            titulo = EXCLUDED.titulo,
            taxa_real_anual = EXCLUDED.taxa_real_anual,
            fonte = EXCLUDED.fonte,
            coletado_em = now()
        RETURNING data_referencia, titulo, taxa_real_anual, fonte, coletado_em
    """
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            sql,
            {
                "data_referencia": data_referencia,
                "titulo": titulo,
                "taxa_real_anual": taxa_real_anual,
                "fonte": fonte,
            },
        )
        row = cur.fetchone()
        conn.commit()
    assert row is not None
    return MacroNTNB(
        data_referencia=row["data_referencia"],
        titulo=row["titulo"],
        taxa_real_anual=row["taxa_real_anual"],
        fonte=row["fonte"],
        coletado_em=row["coletado_em"],
    )
