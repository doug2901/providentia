"""Testes offline e determinísticos dos coletores ETL (fixtures + httpx.MockTransport)."""

from __future__ import annotations

import io
import zipfile
from datetime import date
from decimal import Decimal

import httpx

from src.domain.models import SetorBESST, TipoAcao, TipoProvento
from src.etl.collectors.base import (
    normalizar_cnpj,
    parse_decimal_ptbr,
    validar_taxa_ntnb,
    validar_variacao_preco,
)
from src.etl.collectors.cvm import parse_cvm_zip_balancos
from src.etl.collectors.mercado import CotacaoExtraida, coletar_mercado, parse_brapi_quote
from src.etl.collectors.setorial import (
    parse_bcb_ifdata_json,
    parse_statusinvest_html,
    parse_susep_ses_csv,
)
from src.etl.collectors.tesouro import coletar_ntnb, parse_tesouro_ntnb_csv
from src.repository.ativos_repo import (
    criar_ativo,
    deletar_ativo_por_ticker,
    obter_ultima_cotacao,
)
from src.repository.connection import get_connection


def test_utilitarios_base_e_circuit_breakers() -> None:
    assert normalizar_cnpj("60.872.504/0001-23") == "60872504000123"
    assert parse_decimal_ptbr("R$ 1.234,56") == Decimal("1234.56")
    assert parse_decimal_ptbr("6,54%") == Decimal("6.54")
    assert parse_decimal_ptbr("1234.56") == Decimal("1234.56")
    assert parse_decimal_ptbr("-") is None

    assert validar_taxa_ntnb(Decimal("0.065")) is True
    assert validar_taxa_ntnb(Decimal("0.25")) is False
    assert validar_taxa_ntnb(Decimal("-0.01")) is False

    assert validar_variacao_preco(Decimal("12.00"), Decimal("10.00")) is True
    assert validar_variacao_preco(Decimal("16.00"), Decimal("10.00")) is False
    assert validar_variacao_preco(Decimal("0"), Decimal("10.00")) is False


def test_parser_tesouro_ntnb_csv_e_coleta_mock() -> None:
    csv_fixture = "\n".join(
        [
            "Tipo Titulo;Data Vencimento;Data Base;Taxa Compra Manha",
            "Tesouro Selic;01/03/2029;03/01/2005;0,12",
            "Tesouro IPCA+;15/05/2017;03/01/2005;6,45",
            "Tesouro IPCA+;15/05/2035;03/01/2005;6,80",
            "Tesouro IPCA+;15/05/2020;03/01/2005;99,99",  # Rejeitado pelo circuit breaker
        ]
    )
    parsed = parse_tesouro_ntnb_csv(csv_fixture)
    assert parsed is not None
    dt_ref, titulo, taxa = parsed
    assert dt_ref == date(2005, 1, 3)
    assert titulo == "Tesouro IPCA+ 2017"
    assert taxa == Decimal("0.064500")

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=csv_fixture.encode("utf-8"))

    try:
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            res = coletar_ntnb(client=client)
        assert res.status == "SUCESSO"
        assert res.registros_afetados == 1
    finally:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM macro_ntnb_diaria WHERE data_referencia = %s", (dt_ref,))
            cur.execute("DELETE FROM etl_execucao WHERE job_nome = 'ntnb'")
            conn.commit()


def test_parser_brapi_fallback_yfinance_e_circuit_breaker() -> None:
    payload = {
        "results": [
            {
                "symbol": "TETF3",
                "regularMarketPrice": 25.0,
                "regularMarketTime": "2026-06-15T20:00:00.000Z",
                "historicalDataPrice": [
                    {"close": 25.0, "volume": 1000000},
                    {"close": 25.0, "volume": 2000000},
                ],
                "dividendsData": {
                    "cashDividends": [
                        {
                            "label": "JCP",
                            "rate": 0.5,
                            "lastDatePrior": "2026-05-10",
                            "paymentDate": "2026-05-25",
                        },
                        {
                            "label": "DIVIDENDO",
                            "rate": 1.25,
                            "lastDatePrior": "2026-04-10",
                            "paymentDate": "2026-04-20",
                        },
                    ]
                },
            }
        ]
    }
    cot = parse_brapi_quote(payload)
    assert cot is not None
    assert cot.preco_fechamento == Decimal("25.000000")
    assert cot.adtv_21d == Decimal("37500000.000000")
    assert len(cot.proventos) == 2
    assert cot.proventos[0].tipo == TipoProvento.JCP
    assert cot.proventos[1].tipo == TipoProvento.DIVIDENDO

    # Fallback yfinance quando brapi retorna 429
    ticker = "TETF3"
    deletar_ativo_por_ticker(ticker)
    try:
        ativo = criar_ativo(
            ticker=ticker,
            nome="Ativo Teste ETL Mercado",
            setor_besst=SetorBESST.BANCOS,
            tipo_acao=TipoAcao.ON,
            tag_along=Decimal("1.00"),
        )

        def handler_429(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(429, text="Rate limited")

        def fake_yf(symbol: str) -> CotacaoExtraida:
            return CotacaoExtraida(
                ticker=symbol,
                data_pregao=date(2026, 6, 15),
                preco_fechamento=Decimal("20.000000"),
                adtv_21d=Decimal("12000000.000000"),
                fonte="yfinance",
                proventos=(),
            )

        with httpx.Client(transport=httpx.MockTransport(handler_429)) as client:
            res = coletar_mercado(tickers=[ticker], client=client, yfinance_fetcher=fake_yf)
        assert res.status == "SUCESSO"
        salva = obter_ultima_cotacao(ativo.id)
        assert salva is not None
        assert salva.fonte == "yfinance"
        assert salva.preco_fechamento == Decimal("20.000000")

        # Circuit breaker rejeita salto > 50% (20.00 -> 40.00)
        def fake_yf_absurdo(symbol: str) -> CotacaoExtraida:
            return CotacaoExtraida(
                ticker=symbol,
                data_pregao=date(2026, 6, 16),
                preco_fechamento=Decimal("40.000000"),
                adtv_21d=Decimal("12000000.000000"),
                fonte="yfinance",
                proventos=(),
            )

        with httpx.Client(transport=httpx.MockTransport(handler_429)) as client:
            res_cb = coletar_mercado(
                tickers=[ticker], client=client, yfinance_fetcher=fake_yf_absurdo
            )
        assert res_cb.status == "ERRO"
        assert any("circuit breaker" in err for err in res_cb.erros)
    finally:
        deletar_ativo_por_ticker(ticker)
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM etl_execucao WHERE job_nome = 'mercado'")
            conn.commit()


def test_parser_cvm_zip_dre_con() -> None:
    dre_csv = "\n".join(
        [
            "CNPJ_CIA;ORDEM_EXERC;CD_CONTA;DS_CONTA;DT_FIM_EXERC;VL_CONTA;ESCALA_MOEDA",
            "60.872.504/0001-23;ÚLTIMO;3.09;Lucro/Prejuízo Consolidado;2025-12-31;45849000,00;MIL",
            "07.859.971/0001-30;ÚLTIMO;3.11;Lucro/Prejuízo Consolidado;2025-12-31;1579863,00;MIL",
            "07.859.971/0001-30;PENÚLTIMO;3.11;Lucro Consolidado;2024-12-31;1400000,00;MIL",
            "07.859.971/0001-30;ÚLTIMO;3.01;Receita Líquida;2025-12-31;99999999,00;MIL",
            "11.111.111/0001-11;ÚLTIMO;3.11;Lucro/Prejuízo Consolidado;2025-12-31;500,00;MIL",
        ]
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("dfp_cia_aberta_DRE_con_2025.csv", dre_csv.encode("latin-1"))

    parsed = parse_cvm_zip_balancos(buf.getvalue(), {"60872504000123", "07859971000130"})
    assert parsed == {
        ("60872504000123", 2025): Decimal("45849000000.000000"),
        ("07859971000130", 2025): Decimal("1579863000.000000"),
    }


def test_parsers_setoriais_bcb_susep_e_statusinvest() -> None:
    bcb_payload = [
        {"CNPJ": "00.000.000/0001-91", "IndiceBasileia": "14,8", "ROE": "21,0"},
        {"CNPJ": "99.999.999/0001-99", "IndiceBasileia": "12,0"},
    ]
    bcb = parse_bcb_ifdata_json(bcb_payload, {"00000000000191"})
    assert bcb["00000000000191"]["indice_basileia"] == Decimal("0.148000")
    assert bcb["00000000000191"]["roe"] == Decimal("0.210000")

    susep_csv = "\n".join(
        [
            "CNPJ;PREMIOS_GANHOS;SINISTROS_OCORRIDOS;DESPESAS_COMERCIAIS",
            "22.543.331/0001-00;1000,00;300,00;420,00",
        ]
    )
    susep = parse_susep_ses_csv(susep_csv, {"22543331000100"})
    assert susep["22543331000100"]["sinistralidade"] == Decimal("0.300000")
    assert susep["22543331000100"]["indice_combinado"] == Decimal("0.720000")

    html = """
    <html><body>
      <div class="item"><h3 class="title">ROE</h3><strong class="value">22,5%</strong></div>
      <div class="item"><h3 class="title">P/VP</h3><strong class="value">1,45</strong></div>
      <div class="item"><h3 class="title">LPA</h3><strong class="value">4,50</strong></div>
      <div class="item"><h3 class="title">Tag Along</h3><strong class="value">100%</strong></div>
    </body></html>
    """
    si = parse_statusinvest_html(html)
    assert si["roe"] == Decimal("0.225000")
    assert si["p_vp"] == Decimal("1.450000")
    assert si["lpa_12m"] == Decimal("4.500000")
    assert si["tag_along"] == Decimal("1.000000")

    # Degradação segura se o layout HTML mudar
    assert parse_statusinvest_html("<html><div>sem dados</div></html>") == {}
