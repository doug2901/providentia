"""Coletores setoriais BESST: BCB IF.data, SUSEP SES e scraper StatusInvest."""

from __future__ import annotations

import csv
import io
import logging
from datetime import date
from decimal import Decimal
from typing import Any

import httpx

from src.domain.models import IndicadorTrimestral
from src.etl.collectors.base import (
    ResultadoColeta,
    StatusColeta,
    http_get_with_retry,
    normalizar_cnpj,
    parse_decimal_ptbr,
    quantize_6,
)
from src.repository.ativos_repo import (
    atualizar_ativo,
    listar_ativos,
    upsert_indicador_trimestral,
)
from src.repository.etl_repo import finalizar_etl, registrar_inicio_etl

logger = logging.getLogger("providentia.etl.setorial")

STATUSINVEST_ACOES_URL = "https://statusinvest.com.br/acoes/{ticker}"

_STATUSINVEST_MAP: dict[str, str] = {
    "ROE": "roe",
    "P/VP": "p_vp",
    "LPA": "lpa_12m",
    "DÍV. LÍQUIDA / EBITDA": "divida_liquida_ebitda",
    "DIV. LIQUIDA / EBITDA": "divida_liquida_ebitda",
    "DÍV. LÍQ. / EBITDA": "divida_liquida_ebitda",
    "MARGEM EBITDA": "margem_ebitda",
    "TAG ALONG": "tag_along",
}
_CAMPOS_PERCENTUAIS = {"roe", "margem_ebitda", "tag_along"}


def parse_bcb_ifdata_json(
    payload: list[dict[str, Any]],
    cnpjs_alvo: set[str],
) -> dict[str, dict[str, Decimal]]:
    """Extrai Basileia, inadimplência e ROE do JSON do BCB IF.data."""
    resultado: dict[str, dict[str, Decimal]] = {}
    for item in payload:
        cnpj = normalizar_cnpj(str(item.get("CNPJ") or item.get("cnpj") or ""))
        if not cnpj or cnpj not in cnpjs_alvo:
            continue

        metricas: dict[str, Decimal] = {}
        for origem, destino in (
            ("IndiceBasileia", "indice_basileia"),
            ("indice_basileia", "indice_basileia"),
            ("Inadimplencia90d", "inadimplencia_90d"),
            ("inadimplencia_90d", "inadimplencia_90d"),
            ("ROE", "roe"),
            ("roe", "roe"),
        ):
            if origem not in item:
                continue
            val = parse_decimal_ptbr(item.get(origem))
            if val is None:
                continue
            if abs(val) > Decimal("1"):
                val = val / Decimal("100")
            metricas[destino] = quantize_6(val)

        if metricas:
            resultado[cnpj] = metricas
    return resultado


def parse_susep_ses_csv(
    csv_text: str,
    cnpjs_alvo: set[str],
) -> dict[str, dict[str, Decimal]]:
    """Calcula sinistralidade e Índice Combinado (RN-22/23) a partir do CSV SES/SUSEP."""
    reader = csv.DictReader(io.StringIO(csv_text), delimiter=";")
    resultado: dict[str, dict[str, Decimal]] = {}

    for row in reader:
        cnpj = normalizar_cnpj(row.get("CNPJ") or row.get("CO_CNPJ"))
        if not cnpj or cnpj not in cnpjs_alvo:
            continue

        premios = parse_decimal_ptbr(row.get("PREMIOS_GANHOS"))
        sinistros = parse_decimal_ptbr(row.get("SINISTROS_OCORRIDOS"))
        despesas = parse_decimal_ptbr(row.get("DESPESAS_COMERCIAIS")) or Decimal("0")
        if premios is None or premios <= Decimal("0") or sinistros is None:
            continue

        sinistralidade = quantize_6(sinistros / premios)
        indice_combinado = quantize_6((sinistros + despesas) / premios)
        resultado[cnpj] = {
            "sinistralidade": sinistralidade,
            "indice_combinado": indice_combinado,
        }
    return resultado


def parse_statusinvest_html(html: str) -> dict[str, Decimal]:
    """Parser defensivo do HTML do StatusInvest (degrada retornando {} se o layout mudar)."""
    if not html or not html.strip():
        return {}
    try:
        from bs4 import BeautifulSoup

        soup = BeautifulSoup(html, "lxml")
        encontrados: dict[str, Decimal] = {}

        for bloco in soup.select("div.item"):
            titulo_el = bloco.select_one("h3.title")
            valor_el = bloco.select_one("strong.value")
            if titulo_el is None or valor_el is None:
                continue
            titulo = titulo_el.get_text(strip=True).upper()
            campo = _STATUSINVEST_MAP.get(titulo)
            if campo is None:
                continue
            val = parse_decimal_ptbr(valor_el.get_text(strip=True))
            if val is None:
                continue
            if campo in _CAMPOS_PERCENTUAIS and abs(val) > Decimal("1"):
                val = val / Decimal("100")
            encontrados[campo] = quantize_6(val)
        return encontrados
    except Exception as exc:  # noqa: BLE001
        logger.warning("Falha no parse defensivo de HTML StatusInvest: %s", exc)
        return {}


def coletar_setorial(
    *,
    tickers: list[str] | None = None,
    client: httpx.Client | None = None,
) -> ResultadoColeta:
    """Coleta indicadores complementares via StatusInvest e mescla no ``fonte_map``."""
    exec_id = registrar_inicio_etl(job_nome="setorial", fonte="statusinvest")
    filtro = {t.strip().upper() for t in tickers} if tickers else None
    ativos = [
        a for a in listar_ativos(apenas_monitorados=True) if filtro is None or a.ticker in filtro
    ]

    hoje = date.today()
    trimestre = ((hoje.month - 1) // 3) + 1
    registros = 0
    erros: list[str] = []
    sucessos = 0

    for ativo in ativos:
        try:
            url = STATUSINVEST_ACOES_URL.format(ticker=ativo.ticker.lower())
            resp = http_get_with_retry(url, client=client, retries=2)
            metricas = parse_statusinvest_html(resp.text)
            if not metricas:
                erros.append(f"{ativo.ticker}: nenhum indicador extraído do StatusInvest.")
                continue

            if "tag_along" in metricas:
                tag = metricas["tag_along"]
                if Decimal("0") <= tag <= Decimal("1"):
                    atualizar_ativo(ativo.ticker, tag_along=tag)
                    registros += 1

            ind = IndicadorTrimestral(
                ano=hoje.year,
                trimestre=trimestre,
                lpa_12m=metricas.get("lpa_12m"),
                roe=metricas.get("roe"),
                p_vp=metricas.get("p_vp"),
                divida_liquida_ebitda=metricas.get("divida_liquida_ebitda"),
                margem_ebitda=metricas.get("margem_ebitda"),
            )
            fmap = {
                chave: "statusinvest"
                for chave in metricas
                if chave != "tag_along"
            }
            if fmap:
                upsert_indicador_trimestral(
                    ativo_id=ativo.id,
                    indicador=ind,
                    data_referencia=hoje,
                    fonte_map=fmap,
                )
                registros += 1
            sucessos += 1
        except Exception as exc:  # noqa: BLE001
            erros.append(f"{ativo.ticker}: {exc}")

    status: StatusColeta
    if erros and sucessos > 0:
        status = "PARCIAL"
    elif erros and ativos:
        status = "ERRO"
    else:
        status = "SUCESSO"

    finalizar_etl(
        exec_id,
        status=status,
        registros_afetados=registros,
        erro_detalhe={"erros": erros} if erros else None,
    )
    return ResultadoColeta(
        job_nome="setorial",
        fonte="statusinvest",
        status=status,
        registros_afetados=registros,
        erros=tuple(erros),
    )
