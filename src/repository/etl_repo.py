"""Repositório de observabilidade das execuções do pipeline ETL."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from psycopg.types.json import Jsonb

from src.repository.connection import get_connection


@dataclass(frozen=True, slots=True)
class EtlExecucaoRecord:
    id: int
    job_nome: str
    fonte: str
    iniciado_em: datetime
    finalizado_em: datetime | None
    status: str
    registros_afetados: int
    erro_detalhe: dict[str, Any] | None


def registrar_inicio_etl(job_nome: str, fonte: str) -> int:
    sql = """
        INSERT INTO etl_execucao (job_nome, fonte, status)
        VALUES (%(job_nome)s, %(fonte)s, 'EM_EXECUCAO')
        RETURNING id
    """
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(sql, {"job_nome": job_nome, "fonte": fonte})
        row = cur.fetchone()
        conn.commit()
    assert row is not None
    return int(row["id"])


def finalizar_etl(
    execucao_id: int,
    status: str,
    registros_afetados: int,
    erro_detalhe: dict[str, Any] | None = None,
) -> None:
    sql = """
        UPDATE etl_execucao
        SET finalizado_em = now(),
            status = %(status)s,
            registros_afetados = %(registros_afetados)s,
            erro_detalhe = %(erro_detalhe)s
        WHERE id = %(id)s
    """
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            sql,
            {
                "id": execucao_id,
                "status": status,
                "registros_afetados": registros_afetados,
                "erro_detalhe": Jsonb(erro_detalhe) if erro_detalhe is not None else None,
            },
        )
        conn.commit()


def listar_execucoes_etl(limit: int = 20) -> list[EtlExecucaoRecord]:
    sql = """
        SELECT id, job_nome, fonte, iniciado_em, finalizado_em,
               status, registros_afetados, erro_detalhe
        FROM etl_execucao
        ORDER BY iniciado_em DESC, id DESC
        LIMIT %(limit)s
    """
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(sql, {"limit": limit})
        rows = cur.fetchall()
    return [
        EtlExecucaoRecord(
            id=row["id"],
            job_nome=row["job_nome"],
            fonte=row["fonte"],
            iniciado_em=row["iniciado_em"],
            finalizado_em=row["finalizado_em"],
            status=row["status"],
            registros_afetados=row["registros_afetados"],
            erro_detalhe=dict(row["erro_detalhe"]) if row["erro_detalhe"] else None,
        )
        for row in rows
    ]


def limpar_dados_mercado_e_carteira() -> None:
    """Limpa todos os dados operacionais preservando apenas ``configuracao_global``."""
    sql = """
        TRUNCATE TABLE
            carteira_lancamento,
            auditoria_manual,
            snapshot_avaliacao,
            indicador_trimestral,
            balanco_anual,
            provento,
            mercado_cotacao_diaria,
            macro_ntnb_diaria,
            ativo,
            etl_execucao
        RESTART IDENTITY CASCADE
    """
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(sql)
        conn.commit()
