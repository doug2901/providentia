"""Coletor de cotações, ADTV 21d e proventos: brapi.dev (primário) + yfinance (fallback)."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import httpx

from src.config import get_settings
from src.domain.models import TipoProvento
from src.etl.collectors.base import (
    ResultadoColeta,
    StatusColeta,
    http_get_with_retry,
    parse_decimal_ptbr,
    quantize_6,
    validar_variacao_preco,
)
from src.repository.ativos_repo import (
    listar_ativos,
    obter_ultima_cotacao,
    upsert_cotacao,
)
from src.repository.etl_repo import finalizar_etl, registrar_inicio_etl
from src.repository.proventos_repo import upsert_provento

logger = logging.getLogger("providentia.etl.mercado")

BRAPI_QUOTE_URL = "https://brapi.dev/api/quote/{ticker}"


@dataclass(frozen=True, slots=True)
class ProventoExtraido:
    tipo: TipoProvento
    data_com: date
    data_pagamento: date
    valor_bruto_ajustado: Decimal
    eh_extraordinario: bool = False


@dataclass(frozen=True, slots=True)
class CotacaoExtraida:
    ticker: str
    data_pregao: date
    preco_fechamento: Decimal
    adtv_21d: Decimal
    fonte: str
    proventos: tuple[ProventoExtraido, ...] = ()


def _parse_iso_date(raw: Any) -> date | None:
    if not raw:
        return None
    if isinstance(raw, date) and not isinstance(raw, datetime):
        return raw
    if isinstance(raw, datetime):
        return raw.date()
    texto = str(raw).strip()
    if len(texto) >= 10:
        try:
            return date.fromisoformat(texto[:10])
        except ValueError:
            pass
    for fmt in ("%d/%m/%Y", "%Y-%m-%dT%H:%M:%S.%fZ"):
        try:
            return datetime.strptime(texto, fmt).date()
        except ValueError:
            continue
    return None


def parse_brapi_quote(payload: dict[str, Any]) -> CotacaoExtraida | None:
    """Converte resposta JSON da API ``brapi.dev`` em ``CotacaoExtraida`` (Decimal)."""
    results = payload.get("results")
    if not isinstance(results, list) or not results:
        return None

    item = results[0]
    ticker = str(item.get("symbol") or "").strip().upper()
    preco = parse_decimal_ptbr(item.get("regularMarketPrice"))
    if not ticker or preco is None or preco <= Decimal("0"):
        return None

    data_pregao = _parse_iso_date(item.get("regularMarketTime")) or date.today()

    # Calcula ADTV 21d usando historicalDataPrice quando disponível
    historico = item.get("historicalDataPrice") or []
    volumes_financeiros: list[Decimal] = []
    if isinstance(historico, list):
        for candle in historico[-21:]:
            if not isinstance(candle, dict):
                continue
            close = parse_decimal_ptbr(candle.get("close"))
            vol = parse_decimal_ptbr(candle.get("volume"))
            if close is not None and vol is not None and close > 0 and vol >= 0:
                volumes_financeiros.append(close * vol)

    if volumes_financeiros:
        adtv_21d = quantize_6(
            sum(volumes_financeiros, start=Decimal("0")) / Decimal(len(volumes_financeiros))
        )
    else:
        avg_vol_10d = parse_decimal_ptbr(item.get("averageDailyVolume10Day")) or Decimal("0")
        adtv_21d = quantize_6(preco * max(Decimal("0"), avg_vol_10d))

    proventos: list[ProventoExtraido] = []
    cash_divs = (item.get("dividendsData") or {}).get("cashDividends") or []
    if isinstance(cash_divs, list):
        for div in cash_divs:
            if not isinstance(div, dict):
                continue
            rate = parse_decimal_ptbr(div.get("rate"))
            data_com = _parse_iso_date(div.get("lastDatePrior"))
            data_pag = _parse_iso_date(div.get("paymentDate")) or data_com
            if rate is None or rate <= Decimal("0") or data_com is None or data_pag is None:
                continue
            label = str(div.get("label") or "").upper()
            tipo = (
                TipoProvento.JCP
                if ("JCP" in label or "JSCP" in label)
                else TipoProvento.DIVIDENDO
            )
            proventos.append(
                ProventoExtraido(
                    tipo=tipo,
                    data_com=data_com,
                    data_pagamento=data_pag,
                    valor_bruto_ajustado=quantize_6(rate),
                    eh_extraordinario=False,
                )
            )

    return CotacaoExtraida(
        ticker=ticker,
        data_pregao=data_pregao,
        preco_fechamento=quantize_6(preco),
        adtv_21d=adtv_21d,
        fonte="brapi",
        proventos=tuple(proventos),
    )


def extrair_via_yfinance(ticker: str) -> CotacaoExtraida | None:
    """Fallback gratuito via yfinance (lazy import para manter imagem API enxuta)."""
    import yfinance as yf  # type: ignore[import-untyped]

    symbol = ticker.upper()
    sa_ticker = yf.Ticker(f"{symbol}.SA")
    hist = sa_ticker.history(period="2mo", auto_adjust=False)
    if hist is None or hist.empty:
        return None

    ultimos_21 = hist.tail(21)
    preco_raw = ultimos_21["Close"].iloc[-1]
    preco = parse_decimal_ptbr(float(preco_raw))
    if preco is None or preco <= Decimal("0"):
        return None

    idx_last = ultimos_21.index[-1]
    data_pregao = idx_last.date() if hasattr(idx_last, "date") else date.today()

    vols_fin: list[Decimal] = []
    for _, row in ultimos_21.iterrows():
        c = parse_decimal_ptbr(float(row["Close"]))
        v = parse_decimal_ptbr(float(row["Volume"]))
        if c is not None and v is not None and c > 0 and v >= 0:
            vols_fin.append(c * v)
    adtv_21d = (
        quantize_6(sum(vols_fin, start=Decimal("0")) / Decimal(len(vols_fin)))
        if vols_fin
        else Decimal("0")
    )

    proventos: list[ProventoExtraido] = []
    div_series = sa_ticker.dividends
    if div_series is not None and not div_series.empty:
        for dt_idx, val in div_series.tail(40).items():
            valor = parse_decimal_ptbr(float(val))
            dt_ev = dt_idx.date() if hasattr(dt_idx, "date") else None
            if valor is None or valor <= Decimal("0") or dt_ev is None:
                continue
            proventos.append(
                ProventoExtraido(
                    tipo=TipoProvento.DIVIDENDO,
                    data_com=dt_ev,
                    data_pagamento=dt_ev,
                    valor_bruto_ajustado=quantize_6(valor),
                    eh_extraordinario=False,
                )
            )

    return CotacaoExtraida(
        ticker=symbol,
        data_pregao=data_pregao,
        preco_fechamento=quantize_6(preco),
        adtv_21d=adtv_21d,
        fonte="yfinance",
        proventos=tuple(proventos),
    )


def coletar_mercado(
    *,
    tickers: list[str] | None = None,
    client: httpx.Client | None = None,
    yfinance_fetcher: Callable[[str], CotacaoExtraida | None] | None = None,
) -> ResultadoColeta:
    """Atualiza cotações, ADTV 21d e proventos de ativos monitorados com fallback automático."""
    exec_id = registrar_inicio_etl(job_nome="mercado", fonte="brapi+yfinance")
    settings = get_settings()
    fetcher_fallback = yfinance_fetcher if yfinance_fetcher is not None else extrair_via_yfinance

    filtro = {t.strip().upper() for t in tickers} if tickers else None
    ativos = [
        a for a in listar_ativos(apenas_monitorados=True) if filtro is None or a.ticker in filtro
    ]

    registros = 0
    erros: list[str] = []
    sucessos_ativo = 0

    for ativo in ativos:
        extraido: CotacaoExtraida | None = None
        params: dict[str, str] = {"range": "1mo", "interval": "1d", "dividends": "true"}
        if settings.brapi_token:
            params["token"] = settings.brapi_token

        try:
            url = BRAPI_QUOTE_URL.format(ticker=ativo.ticker)
            resp = http_get_with_retry(url, params=params, client=client, retries=2)
            extraido = parse_brapi_quote(resp.json())
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "brapi.dev falhou para %s (%s); acionando fallback yfinance.", ativo.ticker, exc
            )

        if extraido is None:
            try:
                extraido = fetcher_fallback(ativo.ticker)
            except Exception as exc:  # noqa: BLE001
                erros.append(f"{ativo.ticker}: falha brapi e yfinance ({exc})")
                continue

        if extraido is None:
            erros.append(f"{ativo.ticker}: nenhum dado retornado por brapi/yfinance.")
            continue

        ultima = obter_ultima_cotacao(ativo.id)
        if not validar_variacao_preco(
            extraido.preco_fechamento,
            ultima.preco_fechamento if ultima else None,
        ):
            erros.append(
                f"{ativo.ticker}: cotação {extraido.preco_fechamento} rejeitada pelo "
                "circuit breaker (variação > 50%)."
            )
            continue

        upsert_cotacao(
            ativo_id=ativo.id,
            data_pregao=extraido.data_pregao,
            preco_fechamento=extraido.preco_fechamento,
            adtv_21d=extraido.adtv_21d,
            fonte=extraido.fonte,
        )
        registros += 1

        for prov in extraido.proventos:
            upsert_provento(
                ativo_id=ativo.id,
                tipo=prov.tipo,
                data_com=prov.data_com,
                data_pagamento=prov.data_pagamento,
                valor_bruto_ajustado=prov.valor_bruto_ajustado,
                valor_bruto_original=prov.valor_bruto_ajustado,
                eh_extraordinario=prov.eh_extraordinario,
                fonte=extraido.fonte,
            )
            registros += 1

        sucessos_ativo += 1

    status: StatusColeta
    if erros and sucessos_ativo > 0:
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
        job_nome="mercado",
        fonte="brapi+yfinance",
        status=status,
        registros_afetados=registros,
        erros=tuple(erros),
    )
