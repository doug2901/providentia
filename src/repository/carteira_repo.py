"""Repositório do livro de lançamentos da carteira (posição derivada + Caixa Selic)."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from src.domain.models import ZERO, PosicaoCarteira, SetorBESST, quantize_6
from src.repository.connection import get_connection


class TipoEventoCarteira(StrEnum):
    COMPRA = "COMPRA"
    VENDA = "VENDA"
    BONIFICACAO = "BONIFICACAO"
    DESDOBRAMENTO = "DESDOBRAMENTO"
    GRUPAMENTO = "GRUPAMENTO"
    PROVENTO_CREDITADO = "PROVENTO_CREDITADO"
    APORTE_CAIXA = "APORTE_CAIXA"
    RESGATE_CAIXA = "RESGATE_CAIXA"
    RENDIMENTO_SELIC = "RENDIMENTO_SELIC"


@dataclass(frozen=True, slots=True)
class LancamentoRecord:
    id: int
    ativo_id: int | None
    ticker: str | None
    data_evento: date
    tipo_evento: TipoEventoCarteira
    quantidade: Decimal
    preco_unitario: Decimal
    valor_total: Decimal
    fator_evento: Decimal | None
    observacao: str | None
    criado_em: datetime


def _row_to_lancamento(row: dict[str, Any]) -> LancamentoRecord:
    return LancamentoRecord(
        id=row["id"],
        ativo_id=row["ativo_id"],
        ticker=row["ticker"],
        data_evento=row["data_evento"],
        tipo_evento=TipoEventoCarteira(row["tipo_evento"]),
        quantidade=row["quantidade"],
        preco_unitario=row["preco_unitario"],
        valor_total=row["valor_total"],
        fator_evento=row["fator_evento"],
        observacao=row["observacao"],
        criado_em=row["criado_em"],
    )


def listar_lancamentos(limit: int = 100, offset: int = 0) -> list[LancamentoRecord]:
    sql = """
        SELECT l.id, l.ativo_id, a.ticker, l.data_evento, l.tipo_evento,
               l.quantidade, l.preco_unitario, l.valor_total,
               l.fator_evento, l.observacao, l.criado_em
        FROM carteira_lancamento l
        LEFT JOIN ativo a ON a.id = l.ativo_id
        ORDER BY l.data_evento DESC, l.id DESC
        LIMIT %(limit)s OFFSET %(offset)s
    """
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(sql, {"limit": limit, "offset": offset})
        rows = cur.fetchall()
    return [_row_to_lancamento(row) for row in rows]


def criar_lancamento(
    data_evento: date,
    tipo_evento: TipoEventoCarteira,
    *,
    ativo_id: int | None = None,
    quantidade: Decimal = ZERO,
    preco_unitario: Decimal = ZERO,
    valor_total: Decimal = ZERO,
    fator_evento: Decimal | None = None,
    observacao: str | None = None,
) -> LancamentoRecord:
    insert_sql = """
        INSERT INTO carteira_lancamento (
            ativo_id, data_evento, tipo_evento, quantidade,
            preco_unitario, valor_total, fator_evento, observacao
        )
        VALUES (
            %(ativo_id)s, %(data_evento)s, %(tipo_evento)s, %(quantidade)s,
            %(preco_unitario)s, %(valor_total)s, %(fator_evento)s, %(observacao)s
        )
        RETURNING id
    """
    select_sql = """
        SELECT l.id, l.ativo_id, a.ticker, l.data_evento, l.tipo_evento,
               l.quantidade, l.preco_unitario, l.valor_total,
               l.fator_evento, l.observacao, l.criado_em
        FROM carteira_lancamento l
        LEFT JOIN ativo a ON a.id = l.ativo_id
        WHERE l.id = %(id)s
    """
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            insert_sql,
            {
                "ativo_id": ativo_id,
                "data_evento": data_evento,
                "tipo_evento": tipo_evento.value,
                "quantidade": quantidade,
                "preco_unitario": preco_unitario,
                "valor_total": valor_total,
                "fator_evento": fator_evento,
                "observacao": observacao,
            },
        )
        inserted = cur.fetchone()
        assert inserted is not None
        cur.execute(select_sql, {"id": inserted["id"]})
        row = cur.fetchone()
        conn.commit()
    assert row is not None
    return _row_to_lancamento(row)


def deletar_lancamento(lancamento_id: int) -> bool:
    sql = "DELETE FROM carteira_lancamento WHERE id = %(id)s"
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(sql, {"id": lancamento_id})
        deleted = cur.rowcount > 0
        conn.commit()
    return deleted


def calcular_posicoes_atuais() -> list[PosicaoCarteira]:
    """Deriva a posição atual em ações reproduzindo o livro em ordem cronológica."""
    sql_eventos = """
        SELECT l.ativo_id, l.tipo_evento, l.quantidade, l.fator_evento
        FROM carteira_lancamento l
        WHERE l.ativo_id IS NOT NULL
          AND l.tipo_evento IN ('COMPRA', 'VENDA', 'BONIFICACAO', 'DESDOBRAMENTO', 'GRUPAMENTO')
        ORDER BY l.data_evento ASC, l.id ASC
    """
    sql_ativos = """
        SELECT a.id, a.ticker, a.setor_besst, a.peso_alvo,
               COALESCE(c.preco_fechamento, 0) AS preco_atual
        FROM ativo a
        LEFT JOIN LATERAL (
            SELECT preco_fechamento
            FROM mercado_cotacao_diaria
            WHERE ativo_id = a.id
            ORDER BY data_pregao DESC
            LIMIT 1
        ) c ON TRUE
        WHERE a.id = ANY(%(ids)s)
        ORDER BY a.ticker
    """
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(sql_eventos)
        eventos = cur.fetchall()

        qtd_por_ativo: dict[int, Decimal] = defaultdict(lambda: ZERO)
        for ev in eventos:
            aid = int(ev["ativo_id"])
            tipo = ev["tipo_evento"]
            if tipo in ("COMPRA", "BONIFICACAO"):
                qtd_por_ativo[aid] += ev["quantidade"]
            elif tipo == "VENDA":
                qtd_por_ativo[aid] = max(ZERO, qtd_por_ativo[aid] - ev["quantidade"])
            elif tipo == "DESDOBRAMENTO" and ev["fator_evento"]:
                qtd_por_ativo[aid] = quantize_6(qtd_por_ativo[aid] * ev["fator_evento"])
            elif tipo == "GRUPAMENTO" and ev["fator_evento"]:
                qtd_por_ativo[aid] = quantize_6(qtd_por_ativo[aid] / ev["fator_evento"])

        ativos_com_saldo = [aid for aid, qtd in qtd_por_ativo.items() if qtd > ZERO]
        if not ativos_com_saldo:
            return []

        cur.execute(sql_ativos, {"ids": ativos_com_saldo})
        rows = cur.fetchall()

    return [
        PosicaoCarteira(
            ticker=row["ticker"],
            setor_besst=SetorBESST(row["setor_besst"]),
            quantidade=quantize_6(qtd_por_ativo[row["id"]]),
            preco_atual=row["preco_atual"],
            peso_alvo=row["peso_alvo"],
        )
        for row in rows
    ]


def calcular_saldo_caixa_selic() -> Decimal:
    """Deriva o saldo líquido em Caixa de Oportunidade (Tesouro Selic)."""
    sql = """
        SELECT COALESCE(
            SUM(
                CASE tipo_evento
                    WHEN 'APORTE_CAIXA' THEN valor_total
                    WHEN 'RENDIMENTO_SELIC' THEN valor_total
                    WHEN 'PROVENTO_CREDITADO' THEN valor_total
                    WHEN 'VENDA' THEN valor_total
                    WHEN 'COMPRA' THEN -valor_total
                    WHEN 'RESGATE_CAIXA' THEN -valor_total
                    ELSE 0
                END
            ),
            0
        ) AS saldo
        FROM carteira_lancamento
    """
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(sql)
        row = cur.fetchone()
    assert row is not None
    return quantize_6(row["saldo"])


def calcular_dividendos_mes_anterior(data_ref: date) -> Decimal:
    """Soma os proventos creditados no mês calendário anterior à data de referência."""
    if data_ref.month == 1:
        inicio = date(data_ref.year - 1, 12, 1)
    else:
        inicio = date(data_ref.year, data_ref.month - 1, 1)
    fim = date(data_ref.year, data_ref.month, 1)

    sql = """
        SELECT COALESCE(SUM(valor_total), 0) AS total
        FROM carteira_lancamento
        WHERE tipo_evento = 'PROVENTO_CREDITADO'
          AND data_evento >= %(inicio)s
          AND data_evento < %(fim)s
    """
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(sql, {"inicio": inicio, "fim": fim})
        row = cur.fetchone()
    assert row is not None
    return quantize_6(row["total"])
