"""Coletor de cotações, ADTV 21d, proventos e fundamentos (Yahoo Finance + brapi.dev)."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import httpx

from src.config import get_settings
from src.domain.models import IndicadorTrimestral, TipoAcao, TipoProvento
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
    upsert_balanco_anual,
    upsert_cotacao,
    upsert_indicador_trimestral,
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
class BalancoExtraido:
    ano_fiscal: int
    lucro_liquido: Decimal | None
    acoes_totais: Decimal | None


@dataclass(frozen=True, slots=True)
class CotacaoExtraida:
    ticker: str
    data_pregao: date
    preco_fechamento: Decimal
    adtv_21d: Decimal
    fonte: str
    proventos: tuple[ProventoExtraido, ...] = ()
    indicador: IndicadorTrimestral | None = None
    balancos: tuple[BalancoExtraido, ...] = ()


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


def _buscar_linha_df(df: Any, candidatos: tuple[str, ...]) -> Any | None:
    if df is None or getattr(df, "empty", True):
        return None
    for nome in candidatos:
        if nome in df.index:
            return df.loc[nome]
    return None


def _primeiro_valor_numerico(serie: Any) -> Decimal | None:
    if serie is None:
        return None
    for val in serie.tolist():
        dec = parse_decimal_ptbr(val)
        if dec is not None:
            return dec
    return None


def _calcular_p_vp_media_5a(sa_ticker: Any, bs: Any, shares: Decimal | None) -> Decimal | None:
    if bs is None or getattr(bs, "empty", True) or shares is None or shares <= Decimal("0"):
        return None
    pl_row = _buscar_linha_df(
        bs,
        ("Stockholders Equity", "Common Stock Equity", "Total Equity Gross Minority Interest"),
    )
    if pl_row is None:
        return None
    try:
        hist_5y = sa_ticker.history(period="5y", interval="1mo", auto_adjust=False)
        if hist_5y is None or hist_5y.empty:
            return None
        precos_por_ano: dict[int, list[Decimal]] = {}
        for idx, row in hist_5y.iterrows():
            c = parse_decimal_ptbr(row["Close"])
            if c is not None and c > Decimal("0"):
                precos_por_ano.setdefault(idx.year, []).append(c)

        pvps: list[Decimal] = []
        for col, pl_raw in pl_row.items():
            ano = getattr(col, "year", None)
            pl = parse_decimal_ptbr(pl_raw)
            if ano is None or pl is None or pl <= Decimal("0"):
                continue
            precos_ano = precos_por_ano.get(ano)
            if not precos_ano:
                continue
            preco_medio = sum(precos_ano, start=Decimal("0")) / Decimal(len(precos_ano))
            vpa = pl / shares
            if vpa > Decimal("0"):
                pvps.append(preco_medio / vpa)
        if not pvps:
            return None
        return quantize_6(sum(pvps, start=Decimal("0")) / Decimal(len(pvps)))
    except Exception:  # noqa: BLE001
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


def extrair_via_yfinance(
    ticker: str,
    tipo_acao: TipoAcao | None = None,
) -> CotacaoExtraida | None:
    """Coleta cotação, ADTV 21d, proventos (6+ anos) e fundamentos via Yahoo Finance."""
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

    # Proventos: últimos 6 anos completos + ano corrente (sem truncar pagadoras mensais)
    data_corte = date(date.today().year - 6, 1, 1)
    proventos: list[ProventoExtraido] = []
    div_series = sa_ticker.dividends
    soma_div_12m = Decimal("0")
    limite_12m = date(data_pregao.year - 1, data_pregao.month, min(data_pregao.day, 28))
    if div_series is not None and not div_series.empty:
        for dt_idx, val in div_series.items():
            dt_ev = dt_idx.date() if hasattr(dt_idx, "date") else None
            if dt_ev is None or dt_ev < data_corte:
                continue
            valor = parse_decimal_ptbr(float(val))
            if valor is None or valor <= Decimal("0"):
                continue
            valor_q = quantize_6(valor)
            proventos.append(
                ProventoExtraido(
                    tipo=TipoProvento.DIVIDENDO,
                    data_com=dt_ev,
                    data_pagamento=dt_ev,
                    valor_bruto_ajustado=valor_q,
                    eh_extraordinario=False,
                )
            )
            if dt_ev >= limite_12m:
                soma_div_12m += valor_q

    # Fundamentos TTM / anuais
    info: dict[str, Any] = {}
    try:
        raw_info = sa_ticker.info
        if isinstance(raw_info, dict):
            info = raw_info
    except Exception as exc:  # noqa: BLE001
        logger.debug("Sem info detalhada yfinance para %s: %s", symbol, exc)

    shares = parse_decimal_ptbr(info.get("sharesOutstanding"))
    implied_shares = parse_decimal_ptbr(info.get("impliedSharesOutstanding"))
    net_income_ttm = parse_decimal_ptbr(info.get("netIncomeToCommon"))
    lpa_12m = parse_decimal_ptbr(info.get("trailingEps"))

    # Correção de escala de LPA em Units (ex.: TAEE11, SANB11) quando implied >> shares
    eh_unit = tipo_acao == TipoAcao.UNIT or symbol.endswith("11")
    if (
        eh_unit
        and shares is not None
        and shares > Decimal("0")
        and net_income_ttm is not None
        and implied_shares is not None
        and implied_shares > shares * Decimal("1.5")
    ):
        lpa_12m = quantize_6(net_income_ttm / shares)
    elif lpa_12m is not None:
        lpa_12m = quantize_6(lpa_12m)

    roe = parse_decimal_ptbr(info.get("returnOnEquity"))
    p_vp = parse_decimal_ptbr(info.get("priceToBook"))
    ebitda = parse_decimal_ptbr(info.get("ebitda"))
    margem_ebitda = parse_decimal_ptbr(info.get("ebitdaMargins"))
    total_debt = parse_decimal_ptbr(info.get("totalDebt"))
    total_cash = parse_decimal_ptbr(info.get("totalCash"))
    total_revenue = parse_decimal_ptbr(info.get("totalRevenue"))
    fcl_12m = parse_decimal_ptbr(info.get("freeCashflow"))
    rev_growth = parse_decimal_ptbr(info.get("revenueGrowth"))

    div_liq_ebitda: Decimal | None = None
    if ebitda is not None and ebitda > Decimal("0") and total_debt is not None:
        caixa = total_cash if total_cash is not None else Decimal("0")
        div_liq_ebitda = quantize_6((total_debt - caixa) / ebitda)

    capex_receita: Decimal | None = None
    proventos_pagos_12m: Decimal | None = None
    try:
        cf = sa_ticker.cashflow
        if fcl_12m is None:
            fcl_12m = _primeiro_valor_numerico(_buscar_linha_df(cf, ("Free Cash Flow",)))
        capex = _primeiro_valor_numerico(_buscar_linha_df(cf, ("Capital Expenditure",)))
        if capex is not None and total_revenue is not None and total_revenue > Decimal("0"):
            capex_receita = quantize_6(abs(capex) / total_revenue)
        div_paid = _primeiro_valor_numerico(
            _buscar_linha_df(cf, ("Cash Dividends Paid", "Common Stock Dividend Paid"))
        )
        if div_paid is not None:
            proventos_pagos_12m = quantize_6(abs(div_paid))
    except Exception as exc:  # noqa: BLE001
        logger.debug("Sem cashflow yfinance para %s: %s", symbol, exc)

    if proventos_pagos_12m is None and soma_div_12m > Decimal("0") and shares is not None:
        proventos_pagos_12m = quantize_6(soma_div_12m * shares)

    bs: Any = None
    try:
        bs = sa_ticker.balance_sheet
    except Exception:  # noqa: BLE001
        bs = None
    p_vp_media_5a = _calcular_p_vp_media_5a(sa_ticker, bs, shares)

    balancos: list[BalancoExtraido] = []
    try:
        inc = sa_ticker.income_stmt
        ni_row = _buscar_linha_df(
            inc,
            (
                "Net Income Common Stockholders",
                "Net Income",
                "Net Income From Continuing Operation Net Minority Interest",
            ),
        )
        if ni_row is not None:
            for col, ni_raw in ni_row.items():
                ano_col = getattr(col, "year", None)
                if ano_col is None or ano_col >= data_pregao.year:
                    continue
                ni_dec = parse_decimal_ptbr(ni_raw)
                balancos.append(
                    BalancoExtraido(
                        ano_fiscal=int(ano_col),
                        lucro_liquido=quantize_6(ni_dec) if ni_dec is not None else None,
                        acoes_totais=quantize_6(shares) if shares is not None else None,
                    )
                )
    except Exception as exc:  # noqa: BLE001
        logger.debug("Sem income_stmt yfinance para %s: %s", symbol, exc)

    trimestre = ((data_pregao.month - 1) // 3) + 1
    indicador = IndicadorTrimestral(
        ano=data_pregao.year,
        trimestre=trimestre,
        lpa_12m=lpa_12m,
        roe=quantize_6(roe) if roe is not None else None,
        p_vp=quantize_6(p_vp) if p_vp is not None else None,
        p_vp_media_5a=p_vp_media_5a,
        divida_liquida_ebitda=div_liq_ebitda,
        margem_ebitda=quantize_6(margem_ebitda) if margem_ebitda is not None else None,
        capex_receita=capex_receita,
        fcl_12m=quantize_6(fcl_12m) if fcl_12m is not None else None,
        proventos_pagos_12m=proventos_pagos_12m,
        crescimento_real_premios=quantize_6(rev_growth) if rev_growth is not None else None,
    )

    return CotacaoExtraida(
        ticker=symbol,
        data_pregao=data_pregao,
        preco_fechamento=quantize_6(preco),
        adtv_21d=adtv_21d,
        fonte="yfinance",
        proventos=tuple(proventos),
        indicador=indicador,
        balancos=tuple(balancos),
    )


def _fonte_map_indicador(ind: IndicadorTrimestral, fonte: str) -> dict[str, str]:
    campos = (
        "lpa_12m",
        "roe",
        "p_vp",
        "p_vp_media_5a",
        "divida_liquida_ebitda",
        "margem_ebitda",
        "capex_receita",
        "fcl_12m",
        "proventos_pagos_12m",
        "crescimento_real_premios",
    )
    return {campo: fonte for campo in campos if getattr(ind, campo) is not None}


def coletar_mercado(
    *,
    tickers: list[str] | None = None,
    client: httpx.Client | None = None,
    yfinance_fetcher: Callable[[str], CotacaoExtraida | None] | None = None,
) -> ResultadoColeta:
    """Atualiza cotações, ADTV 21d, proventos e fundamentos (Yahoo Finance ou brapi.dev)."""
    settings = get_settings()
    usar_brapi = bool(settings.brapi_token) or client is not None
    fonte_job = "brapi+yfinance" if usar_brapi else "yfinance"
    exec_id = registrar_inicio_etl(job_nome="mercado", fonte=fonte_job)

    filtro = {t.strip().upper() for t in tickers} if tickers else None
    ativos = [
        a for a in listar_ativos(apenas_monitorados=True) if filtro is None or a.ticker in filtro
    ]

    registros = 0
    erros: list[str] = []
    sucessos_ativo = 0

    for ativo in ativos:
        extraido: CotacaoExtraida | None = None

        if usar_brapi:
            params: dict[str, str] = {"range": "1mo", "interval": "1d", "dividends": "true"}
            if settings.brapi_token:
                params["token"] = settings.brapi_token
            try:
                url = BRAPI_QUOTE_URL.format(ticker=ativo.ticker)
                resp = http_get_with_retry(url, params=params, client=client, retries=2)
                extraido = parse_brapi_quote(resp.json())
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "brapi.dev falhou para %s (%s); acionando fallback yfinance.",
                    ativo.ticker,
                    exc,
                )

        if extraido is None:
            try:
                if yfinance_fetcher is not None:
                    extraido = yfinance_fetcher(ativo.ticker)
                else:
                    extraido = extrair_via_yfinance(ativo.ticker, tipo_acao=ativo.tipo_acao)
            except Exception as exc:  # noqa: BLE001
                erros.append(f"{ativo.ticker}: falha na coleta ({exc})")
                continue

        if extraido is None:
            erros.append(f"{ativo.ticker}: nenhum dado retornado pela fonte de mercado.")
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

        if extraido.indicador is not None:
            fmap = _fonte_map_indicador(extraido.indicador, extraido.fonte)
            upsert_indicador_trimestral(
                ativo_id=ativo.id,
                indicador=extraido.indicador,
                data_referencia=extraido.data_pregao,
                fonte_map=fmap,
            )
            registros += 1

        for bal in extraido.balancos:
            if bal.lucro_liquido is None and bal.acoes_totais is None:
                continue
            upsert_balanco_anual(
                ativo_id=ativo.id,
                ano_fiscal=bal.ano_fiscal,
                lucro_liquido_recorrente=bal.lucro_liquido,
                lpa_recorrente=None,
                proventos_brutos_totais=None,
                acoes_totais=bal.acoes_totais,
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
        fonte=fonte_job,
        status=status,
        registros_afetados=registros,
        erros=tuple(erros),
    )
