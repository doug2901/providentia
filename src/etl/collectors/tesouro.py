"""Coletor oficial do Tesouro Direto (taxa real NTN-B longa — RN-14)."""

from __future__ import annotations

import csv
import io
import logging
from datetime import date, datetime
from decimal import Decimal

import httpx

from src.etl.collectors.base import (
    ResultadoColeta,
    http_get_with_retry,
    parse_decimal_ptbr,
    quantize_6,
    validar_taxa_ntnb,
)
from src.repository.config_repo import upsert_ntnb
from src.repository.etl_repo import finalizar_etl, registrar_inicio_etl

logger = logging.getLogger("providentia.etl.tesouro")

TESOURO_NTNB_CSV_URL = (
    "https://www.tesourotransparente.gov.br/ckan/dataset/"
    "df56aa42-484a-4a59-8184-7676580c81e3/resource/"
    "796d2059-14e9-44e3-80c9-2d9e30b405c1/download/precotaxatesourodireto.csv"
)


def _parse_data_br(raw: str) -> date | None:
    texto = raw.strip()
    if not texto:
        return None
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(texto, fmt).date()
        except ValueError:
            continue
    return None


def parse_tesouro_ntnb_csv(csv_text: str) -> tuple[date, str, Decimal] | None:
    """Seleciona a NTN-B (Tesouro IPCA+) mais próxima de 12 anos na data base mais recente."""
    reader = csv.DictReader(io.StringIO(csv_text), delimiter=";")
    candidatos: list[tuple[date, date, str, Decimal]] = []

    for row in reader:
        tipo = (row.get("Tipo Titulo") or "").strip()
        if "Tesouro IPCA+" not in tipo:
            continue
        data_base = _parse_data_br(row.get("Data Base") or "")
        vencimento = _parse_data_br(row.get("Data Vencimento") or "")
        taxa_pct = parse_decimal_ptbr(row.get("Taxa Compra Manha"))
        if data_base is None or vencimento is None or taxa_pct is None:
            continue

        taxa_anual = quantize_6(taxa_pct / Decimal("100"))
        if not validar_taxa_ntnb(taxa_anual):
            logger.warning("Taxa NTN-B rejeitada pelo circuit breaker: %s", taxa_anual)
            continue

        titulo = f"{tipo} {vencimento.year}"
        candidatos.append((data_base, vencimento, titulo, taxa_anual))

    if not candidatos:
        return None

    ultima_data = max(item[0] for item in candidatos)
    do_dia = [item for item in candidatos if item[0] == ultima_data]

    # Escolhe o vencimento mais próximo de ~12 anos à frente da data_base
    alvo_dias = 12 * 365
    escolhido = min(
        do_dia,
        key=lambda item: abs((item[1] - ultima_data).days - alvo_dias),
    )
    return escolhido[0], escolhido[2], escolhido[3]


def coletar_ntnb(*, client: httpx.Client | None = None) -> ResultadoColeta:
    """Coleta a taxa real da NTN-B longa e persiste em ``macro_ntnb_diaria``."""
    exec_id = registrar_inicio_etl(job_nome="ntnb", fonte="tesouro_direto")
    try:
        response = http_get_with_retry(TESOURO_NTNB_CSV_URL, client=client)
        # Arquivo oficial usa UTF-8-SIG ou ISO-8859-1 dependendo da geração
        try:
            csv_text = response.content.decode("utf-8-sig")
        except UnicodeDecodeError:
            csv_text = response.content.decode("latin-1")

        parsed = parse_tesouro_ntnb_csv(csv_text)
        if parsed is None:
            msg = "Nenhum registro válido de Tesouro IPCA+ encontrado no CSV."
            finalizar_etl(exec_id, status="ERRO", registros_afetados=0, erro_detalhe={"err": msg})
            return ResultadoColeta(
                job_nome="ntnb",
                fonte="tesouro_direto",
                status="ERRO",
                registros_afetados=0,
                erros=(msg,),
            )

        data_ref, titulo, taxa_real = parsed
        upsert_ntnb(
            data_referencia=data_ref,
            titulo=titulo,
            taxa_real_anual=taxa_real,
            fonte="tesouro_direto",
        )
        finalizar_etl(exec_id, status="SUCESSO", registros_afetados=1)
        logger.info("NTN-B atualizada: %s (%s) = %s", titulo, data_ref, taxa_real)
        return ResultadoColeta(
            job_nome="ntnb",
            fonte="tesouro_direto",
            status="SUCESSO",
            registros_afetados=1,
        )
    except Exception as exc:  # noqa: BLE001
        logger.exception("Falha ao coletar NTN-B: %s", exc)
        finalizar_etl(
            exec_id,
            status="ERRO",
            registros_afetados=0,
            erro_detalhe={"error": str(exc)},
        )
        return ResultadoColeta(
            job_nome="ntnb",
            fonte="tesouro_direto",
            status="ERRO",
            registros_afetados=0,
            erros=(str(exc),),
        )
