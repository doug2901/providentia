"""Repositório de proventos históricos e curadoria de extraordinários (RN-08)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from src.domain.models import TipoProvento
from src.repository.connection import get_connection


@dataclass(frozen=True, slots=True)
class ProventoRecord:
    id: int
    ativo_id: int
    ticker: str
    tipo: TipoProvento
    data_com: date
    data_pagamento: date
    valor_bruto_ajustado: Decimal
    valor_bruto_original: Decimal | None
    fator_ajuste: Decimal
    eh_extraordinario: bool
    motivo_extraordinario: str | None
    editado_manualmente: bool
    fonte: str
    atualizado_em: datetime


def _row_to_provento(row: dict[str, Any]) -> ProventoRecord:
    return ProventoRecord(
        id=row["id"],
        ativo_id=row["ativo_id"],
        ticker=row["ticker"],
        tipo=TipoProvento(row["tipo"]),
        data_com=row["data_com"],
        data_pagamento=row["data_pagamento"],
        valor_bruto_ajustado=row["valor_bruto_ajustado"],
        valor_bruto_original=row["valor_bruto_original"],
        fator_ajuste=row["fator_ajuste"],
        eh_extraordinario=row["eh_extraordinario"],
        motivo_extraordinario=row["motivo_extraordinario"],
        editado_manualmente=row["editado_manualmente"],
        fonte=row["fonte"],
        atualizado_em=row["atualizado_em"],
    )


def listar_proventos(ticker: str | None = None) -> list[ProventoRecord]:
    sql = """
        SELECT p.id, p.ativo_id, a.ticker, p.tipo, p.data_com, p.data_pagamento,
               p.valor_bruto_ajustado, p.valor_bruto_original, p.fator_ajuste,
               p.eh_extraordinario, p.motivo_extraordinario, p.editado_manualmente,
               p.fonte, p.atualizado_em
        FROM provento p
        JOIN ativo a ON a.id = p.ativo_id
        WHERE (%(ticker)s::text IS NULL OR a.ticker = UPPER(BTRIM(%(ticker)s::text)))
        ORDER BY p.data_pagamento DESC, p.id DESC
    """
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(sql, {"ticker": ticker})
        rows = cur.fetchall()
    return [_row_to_provento(row) for row in rows]


def upsert_provento(
    ativo_id: int,
    tipo: TipoProvento,
    data_com: date,
    data_pagamento: date,
    valor_bruto_ajustado: Decimal,
    fonte: str,
    *,
    valor_bruto_original: Decimal | None = None,
    fator_ajuste: Decimal = Decimal("1"),
    eh_extraordinario: bool = False,
    motivo_extraordinario: str | None = None,
) -> ProventoRecord:
    """Upsert idempotente protegendo flag manual (editado_manualmente = TRUE)."""
    sql = """
        INSERT INTO provento (
            ativo_id, tipo, data_com, data_pagamento, valor_bruto_ajustado,
            valor_bruto_original, fator_ajuste, eh_extraordinario,
            motivo_extraordinario, fonte
        )
        VALUES (
            %(ativo_id)s, %(tipo)s, %(data_com)s, %(data_pagamento)s, %(valor_bruto_ajustado)s,
            %(valor_bruto_original)s, %(fator_ajuste)s, %(eh_extraordinario)s,
            %(motivo_extraordinario)s, %(fonte)s
        )
        ON CONFLICT (ativo_id, tipo, data_com, data_pagamento) DO UPDATE SET
            valor_bruto_ajustado = EXCLUDED.valor_bruto_ajustado,
            valor_bruto_original = COALESCE(
                EXCLUDED.valor_bruto_original, provento.valor_bruto_original
            ),
            fator_ajuste = EXCLUDED.fator_ajuste,
            eh_extraordinario = CASE
                WHEN provento.editado_manualmente THEN provento.eh_extraordinario
                ELSE EXCLUDED.eh_extraordinario
            END,
            motivo_extraordinario = CASE
                WHEN provento.editado_manualmente THEN provento.motivo_extraordinario
                ELSE EXCLUDED.motivo_extraordinario
            END,
            fonte = EXCLUDED.fonte,
            atualizado_em = now()
        RETURNING id
    """
    select_sql = """
        SELECT p.id, p.ativo_id, a.ticker, p.tipo, p.data_com, p.data_pagamento,
               p.valor_bruto_ajustado, p.valor_bruto_original, p.fator_ajuste,
               p.eh_extraordinario, p.motivo_extraordinario, p.editado_manualmente,
               p.fonte, p.atualizado_em
        FROM provento p
        JOIN ativo a ON a.id = p.ativo_id
        WHERE p.id = %(id)s
    """
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            sql,
            {
                "ativo_id": ativo_id,
                "tipo": tipo.value,
                "data_com": data_com,
                "data_pagamento": data_pagamento,
                "valor_bruto_ajustado": valor_bruto_ajustado,
                "valor_bruto_original": valor_bruto_original,
                "fator_ajuste": fator_ajuste,
                "eh_extraordinario": eh_extraordinario,
                "motivo_extraordinario": motivo_extraordinario,
                "fonte": fonte,
            },
        )
        inserted = cur.fetchone()
        assert inserted is not None
        cur.execute(select_sql, {"id": inserted["id"]})
        row = cur.fetchone()
        conn.commit()
    assert row is not None
    return _row_to_provento(row)


def atualizar_extraordinario(
    provento_id: int,
    eh_extraordinario: bool,
    motivo_extraordinario: str | None = None,
) -> ProventoRecord | None:
    sql = """
        UPDATE provento
        SET eh_extraordinario = %(eh_extraordinario)s,
            motivo_extraordinario = %(motivo_extraordinario)s,
            editado_manualmente = TRUE,
            atualizado_em = now()
        WHERE id = %(provento_id)s
        RETURNING id
    """
    select_sql = """
        SELECT p.id, p.ativo_id, a.ticker, p.tipo, p.data_com, p.data_pagamento,
               p.valor_bruto_ajustado, p.valor_bruto_original, p.fator_ajuste,
               p.eh_extraordinario, p.motivo_extraordinario, p.editado_manualmente,
               p.fonte, p.atualizado_em
        FROM provento p
        JOIN ativo a ON a.id = p.ativo_id
        WHERE p.id = %(id)s
    """
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            sql,
            {
                "provento_id": provento_id,
                "eh_extraordinario": eh_extraordinario,
                "motivo_extraordinario": motivo_extraordinario,
            },
        )
        updated = cur.fetchone()
        if updated is None:
            conn.rollback()
            return None
        cur.execute(select_sql, {"id": updated["id"]})
        row = cur.fetchone()
        conn.commit()
    assert row is not None
    return _row_to_provento(row)
