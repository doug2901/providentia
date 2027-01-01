"""Tela 4 — Carteira & Lançamentos (posição derivada, tetos 20%/35% e extrato do livro)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import pandas as pd
import streamlit as st

from src.ui.api_client import ApiError, ProvidentiaApiClient
from src.ui.formatting import fmt_brl, fmt_num, fmt_pct, to_decimal

TIPOS_EVENTO = [
    "COMPRA",
    "VENDA",
    "BONIFICACAO",
    "DESDOBRAMENTO",
    "GRUPAMENTO",
    "PROVENTO_CREDITADO",
    "APORTE_CAIXA",
    "RESGATE_CAIXA",
    "RENDIMENTO_SELIC",
]
EVENTOS_CAIXA = {"APORTE_CAIXA", "RESGATE_CAIXA", "RENDIMENTO_SELIC"}
EVENTOS_FATOR = {"DESDOBRAMENTO", "GRUPAMENTO"}


def _render_graficos_concentracao(resumo: dict[str, Any]) -> None:
    c_left, c_right = st.columns(2)

    with c_left:
        st.subheader("Concentração por Ativo (teto 20%)")
        pesos_ativo = resumo.get("pesos_por_ativo") or {}
        if pesos_ativo:
            dados_ativo = {
                ticker: float((to_decimal(peso) or Decimal("0")) * Decimal("100"))
                for ticker, peso in pesos_ativo.items()
            }
            df_a = pd.DataFrame(
                {"Peso (%)": dados_ativo, "Teto RN-27 (20%)": {k: 20.0 for k in dados_ativo}}
            )
            st.bar_chart(df_a)
        else:
            st.info("Sem posições em ações.")

    with c_right:
        st.subheader("Concentração por Setor BESST (teto 35%)")
        pesos_setor = resumo.get("pesos_por_setor") or {}
        if pesos_setor:
            dados_setor = {
                setor: float((to_decimal(peso) or Decimal("0")) * Decimal("100"))
                for setor, peso in pesos_setor.items()
            }
            df_s = pd.DataFrame(
                {"Peso (%)": dados_setor, "Teto RN-27 (35%)": {k: 35.0 for k in dados_setor}}
            )
            st.bar_chart(df_s)
        else:
            st.info("Sem posições em ações.")


def _render_form_lancamento(client: ProvidentiaApiClient, tickers: list[str]) -> None:
    st.subheader("Novo Lançamento no Livro")
    tipo = st.selectbox("Tipo de Evento", TIPOS_EVENTO, key="cart_tipo_evento")

    with st.form("form_novo_lancamento"):
        c1, c2 = st.columns(2)
        data_ev = c1.date_input("Data do Evento", value=date.today())

        ticker: str | None = None
        if tipo in EVENTOS_CAIXA:
            c2.caption("Eventos de caixa não possuem ticker.")
        elif tickers:
            ticker = c2.selectbox("Ativo (Ticker)", tickers)
        else:
            ticker = c2.text_input("Ativo (Ticker)")

        quantidade = 0.0
        preco_unit = 0.0
        valor_total = 0.0
        fator_evento: float | None = None

        if tipo in {"COMPRA", "VENDA"}:
            a1, a2, a3 = st.columns(3)
            quantidade = a1.number_input("Quantidade", min_value=0.0, value=100.0, step=1.0)
            preco_unit = a2.number_input("Preço Unitário (R$)", min_value=0.0, value=10.0, step=0.1)
            valor_total = a3.number_input(
                "Valor Total (R$ — 0 = auto Qtd × Preço)",
                min_value=0.0,
                value=0.0,
                step=10.0,
            )
        elif tipo == "BONIFICACAO":
            quantidade = st.number_input("Quantidade Bonificada", min_value=0.0, value=10.0)
        elif tipo in EVENTOS_FATOR:
            fator_evento = st.number_input(
                "Fator do Evento (ex.: 2.0 para 1→2)", min_value=0.0001, value=2.0, step=0.5
            )
        else:
            valor_total = st.number_input("Valor Total (R$)", min_value=0.0, value=500.0, step=50.0)

        observacao = st.text_input("Observação (opcional)")
        enviar = st.form_submit_button("Registrar Lançamento", type="primary")

    if enviar:
        qtd_dec = Decimal(f"{quantidade:.6f}")
        preco_dec = Decimal(f"{preco_unit:.6f}")
        total_dec = Decimal(f"{valor_total:.6f}")
        if tipo in {"COMPRA", "VENDA"} and total_dec == Decimal("0"):
            total_dec = (qtd_dec * preco_dec).quantize(Decimal("0.000001"))

        payload: dict[str, Any] = {
            "data_evento": data_ev.isoformat(),
            "tipo_evento": tipo,
            "quantidade": str(qtd_dec),
            "preco_unitario": str(preco_dec),
            "valor_total": str(total_dec),
            "observacao": observacao.strip() or None,
        }
        if tipo not in EVENTOS_CAIXA:
            payload["ticker"] = (ticker or "").strip().upper()
        if fator_evento is not None:
            payload["fator_evento"] = f"{fator_evento:.6f}"

        try:
            client.criar_lancamento(payload)
            st.success("Lançamento adicionado com sucesso.")
            st.rerun()
        except ApiError as exc:
            st.error(f"Erro ao criar lançamento: {exc.detail}")


def render(client: ProvidentiaApiClient) -> None:
    st.title("💼 Carteira & Lançamentos")
    st.caption("Posição atual derivada do livro cronológico, saldo Caixa Selic e limites RN-27")

    try:
        resumo = client.obter_resumo_carteira()
        lancamentos = client.listar_lancamentos(limit=200)
        ativos = client.listar_ativos(apenas_monitorados=False)
    except ApiError as exc:
        st.error(f"Erro ao carregar carteira: {exc.detail}")
        return

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Patrimônio Total", fmt_brl(resumo["patrimonio_total"]))
    k2.metric("Patrimônio em Ações", fmt_brl(resumo["patrimonio_acoes"]))
    k3.metric("Saldo Caixa Selic", fmt_brl(resumo["saldo_caixa_selic"]))
    k4.metric("Dividendos Mês Anterior", fmt_brl(resumo["dividendos_mes_anterior"]))

    for alerta in resumo.get("alertas_concentracao", []):
        st.warning(f"⚠️ {alerta}")

    posicoes = resumo.get("posicoes") or []
    pesos_ativo = resumo.get("pesos_por_ativo") or {}
    if posicoes:
        st.subheader("Posições Atuais")
        df_pos = pd.DataFrame(
            [
                {
                    "Ticker": p["ticker"],
                    "Setor": p["setor_besst"],
                    "Quantidade": fmt_num(p["quantidade"], 2),
                    "Preço Atual": fmt_brl(p["preco_atual"]),
                    "Valor Atual": fmt_brl(p["valor_atual"]),
                    "Peso Atual": fmt_pct(pesos_ativo.get(p["ticker"])),
                    "Peso Alvo": fmt_pct(p["peso_alvo"]),
                }
                for p in posicoes
            ]
        )
        st.dataframe(df_pos, use_container_width=True, hide_index=True)

    _render_graficos_concentracao(resumo)
    st.divider()

    tickers = [str(a["ticker"]) for a in ativos]
    _render_form_lancamento(client, tickers)
    st.divider()

    st.subheader("Extrato do Livro de Lançamentos")
    if not lancamentos:
        st.info("Nenhum lançamento registrado ainda.")
        return

    df_lanc = pd.DataFrame(
        [
            {
                "ID": item["id"],
                "Data": item["data_evento"],
                "Tipo": item["tipo_evento"],
                "Ticker": item["ticker"] or "CAIXA",
                "Qtd.": fmt_num(item["quantidade"], 2),
                "Preço Unit.": fmt_brl(item["preco_unitario"]),
                "Valor Total": fmt_brl(item["valor_total"]),
                "Fator": fmt_num(item["fator_evento"], 4),
                "Observação": item["observacao"] or "",
            }
            for item in lancamentos
        ]
    )
    st.dataframe(df_lanc, use_container_width=True, hide_index=True)

    ids = [int(item["id"]) for item in lancamentos]
    c_del1, c_del2 = st.columns([2, 1])
    lanc_del = c_del1.selectbox("Selecionar lançamento para estorno", ids)
    c_del2.write("")
    if c_del2.button("🗑️ Estornar Lançamento"):
        try:
            client.deletar_lancamento(int(lanc_del))
            st.success(f"Lançamento #{lanc_del} estornado.")
            st.rerun()
        except ApiError as exc:
            st.error(f"Falha ao estornar lançamento: {exc.detail}")
