"""Tela 3 — Calendário 12 Meses (base data de pagamento, regra 2 de 3 anos — RN-30..32)."""

from __future__ import annotations

from typing import Any

import pandas as pd
import streamlit as st

from src.ui.api_client import ApiError, ProvidentiaApiClient
from src.ui.formatting import NOMES_MESES


def _estilizar_celula(valor: object) -> str:
    if valor == "●":
        return "background-color: #166534; color: #ffffff; font-weight: bold; text-align: center;"
    if valor == "·":
        return "color: #9ca3af; text-align: center;"
    return ""


def render(client: ProvidentiaApiClient) -> None:
    st.title("📅 Calendário de Dividendos (12 Meses)")
    st.caption(
        "Mês habitual quando houve crédito em ≥ 2 dos últimos 3 anos fechados (RN-30 / RN-31)"
    )

    try:
        cal = client.obter_calendario()
    except ApiError as exc:
        st.error(f"Erro ao carregar calendário: {exc.detail}")
        return

    cobertos = cal.get("meses_cobertos_carteira") or []
    descobertos = cal.get("meses_descobertos_carteira") or []
    tem_ancora = bool(cal.get("tem_ancora_mensal"))

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Ano de Referência", str(cal["ano_referencia"]))
    c2.metric("Meses Cobertos (Carteira)", f"{len(cobertos)}/12")
    c3.metric(
        "Meses Descobertos",
        ", ".join(NOMES_MESES[m - 1] for m in descobertos) if descobertos else "Nenhum 🎉",
    )
    c4.metric("Âncora Mensal (RN-32)", "Ativa ✅" if tem_ancora else "Ausente ⚠️")

    apenas_carteira = st.toggle("Exibir apenas ativos em carteira", value=False)
    itens: list[dict[str, Any]] = [
        it for it in cal.get("itens", []) if not apenas_carteira or it["em_carteira"]
    ]

    if not itens:
        st.info("Nenhum ativo encontrado para o filtro selecionado.")
        return

    linhas: list[dict[str, Any]] = []
    totais_mes = {nome: 0 for nome in NOMES_MESES}

    for it in itens:
        meses_set = set(it.get("meses_habituais", []))
        linha: dict[str, Any] = {
            "Ticker": it["ticker"],
            "Setor": it["setor_besst"],
            "Carteira": "Sim" if it["em_carteira"] else "Não",
        }
        for idx, nome in enumerate(NOMES_MESES, start=1):
            if idx in meses_set:
                linha[nome] = "●"
                totais_mes[nome] += 1
            else:
                linha[nome] = "·"
        linhas.append(linha)

    df = pd.DataFrame(linhas)
    styler = df.style.map(_estilizar_celula, subset=list(NOMES_MESES))
    st.dataframe(styler, use_container_width=True, hide_index=True)

    st.subheader("Quantidade de Pagadores por Mês")
    st.bar_chart(pd.DataFrame({"Pagadores": totais_mes}))
