"""Tela 2 — Aporte Mensal (simulação de Score S_i, Caixa Selic e registro no livro)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import pandas as pd
import streamlit as st

from src.ui.api_client import ApiError, ProvidentiaApiClient
from src.ui.formatting import NOMES_MESES, fmt_brl, fmt_num, fmt_pct, to_decimal

SESSION_KEY = "ultimo_plano_aporte"
SESSION_APORTE_NOVO = "ultimo_aporte_novo"


def _registrar_ordens(
    client: ProvidentiaApiClient,
    plano: dict[str, Any],
    aporte_novo: Decimal,
    incluir_aporte_caixa: bool,
) -> None:
    hoje = date.today().isoformat()
    if incluir_aporte_caixa and aporte_novo > Decimal("0"):
        client.criar_lancamento(
            {
                "data_evento": hoje,
                "tipo_evento": "APORTE_CAIXA",
                "valor_total": f"{aporte_novo:.6f}",
                "observacao": "Aporte mensal registrado pela simulação.",
            }
        )
    for item in plano.get("itens", []):
        client.criar_lancamento(
            {
                "ticker": item["ticker"],
                "data_evento": hoje,
                "tipo_evento": "COMPRA",
                "quantidade": str(item["quantidade_comprar"]),
                "preco_unitario": item["preco_atual"],
                "valor_total": item["valor_alocado"],
                "observacao": f"Aporte sugerido (Score {fmt_num(item['score'], 4)}).",
            }
        )


def render(client: ProvidentiaApiClient) -> None:
    st.title("💰 Aporte Mensal")
    st.caption("Priorização por Margem de Segurança, Gap de Peso e Cobertura de Calendário (RN-33)")

    try:
        resumo = client.obter_resumo_carteira()
    except ApiError as exc:
        st.error(f"Erro ao carregar resumo da carteira: {exc.detail}")
        return

    c_top = st.columns(3)
    c_top[0].metric("Dividendos Mês Anterior", fmt_brl(resumo["dividendos_mes_anterior"]))
    c_top[1].metric("Saldo Caixa Selic (RN-28)", fmt_brl(resumo["saldo_caixa_selic"]))
    c_top[2].metric("Patrimônio em Ações", fmt_brl(resumo["patrimonio_acoes"]))

    with st.form("form_simular_aporte"):
        col1, col2, col3 = st.columns([2, 1, 1])
        aporte_novo = col1.number_input(
            "Aporte Novo do Mês (R$)",
            min_value=0.0,
            value=2000.0,
            step=100.0,
            format="%.2f",
        )
        somar_div = col2.checkbox("Somar dividendos do mês anterior", value=True)
        usar_caixa = col3.checkbox("Usar saldo Caixa Selic", value=False)
        simular = st.form_submit_button("Simular Alocação", type="primary")

    if simular:
        aporte_dec = Decimal(f"{aporte_novo:.2f}")
        try:
            plano = client.simular_aporte(
                {
                    "aporte_novo": f"{aporte_dec:.6f}",
                    "somar_dividendos_mes_anterior": somar_div,
                    "usar_caixa_selic": usar_caixa,
                }
            )
            st.session_state[SESSION_KEY] = plano
            st.session_state[SESSION_APORTE_NOVO] = str(aporte_dec)
        except ApiError as exc:
            st.error(f"Erro ao simular aporte: {exc.detail}")
            return

    plano_atual: dict[str, Any] | None = st.session_state.get(SESSION_KEY)
    if plano_atual is None:
        st.info("Informe o valor disponível e clique em **Simular Alocação**.")
        return

    st.divider()
    if plano_atual["destino_selic_total"]:
        st.warning(f"🏦 **Caixa de Oportunidade (RN-28):** {plano_atual['motivo']}")
    else:
        st.success(plano_atual["motivo"])

    k_cols = st.columns(3)
    k_cols[0].metric("Valor Disponível", fmt_brl(plano_atual["valor_disponivel"]))
    k_cols[1].metric("Alocado em Ações", fmt_brl(plano_atual["valor_em_acoes"]))
    k_cols[2].metric("Saldo Residual → Selic", fmt_brl(plano_atual["valor_caixa_selic"]))

    itens = plano_atual.get("itens") or []
    if itens:
        st.subheader("Ordem Sugerida (máx. 2 ativos — RN-33)")
        df_ordens = pd.DataFrame(
            [
                {
                    "Ticker": it["ticker"],
                    "Setor": it["setor_besst"],
                    "Qtd. Comprar": it["quantidade_comprar"],
                    "Preço Ref.": fmt_brl(it["preco_atual"]),
                    "Valor Alocado": fmt_brl(it["valor_alocado"]),
                    "Score S_i": fmt_num(it["score"], 4),
                    "Limitado por Teto": "Sim" if it["limitado_por_teto"] else "Não",
                }
                for it in itens
            ]
        )
        st.dataframe(df_ordens, use_container_width=True, hide_index=True)

        incluir_caixa = st.checkbox(
            "Registrar também APORTE_CAIXA do aporte novo (mantém saldo Caixa Selic coerente)",
            value=True,
        )
        if st.button("✅ Registrar Compras no Livro", type="secondary"):
            aporte_dec = to_decimal(st.session_state.get(SESSION_APORTE_NOVO)) or Decimal("0")
            try:
                _registrar_ordens(client, plano_atual, aporte_dec, incluir_caixa)
                st.session_state.pop(SESSION_KEY, None)
                st.session_state.pop(SESSION_APORTE_NOVO, None)
                st.success("Lançamentos registrados com sucesso no livro da carteira.")
                st.rerun()
            except ApiError as exc:
                st.error(f"Erro ao gravar lançamentos: {exc.detail}")

    meses_desc = plano_atual.get("meses_descobertos") or []
    if meses_desc:
        nomes_desc = ", ".join(NOMES_MESES[m - 1] for m in meses_desc)
        st.caption(f"Meses descobertos considerados na cobertura: **{nomes_desc}**")
    else:
        st.caption("Carteira atual já cobre todos os 12 meses do calendário.")

    scores = plano_atual.get("scores") or []
    if scores:
        st.subheader("Ranking Completo de Scores (S_i)")
        df_scores = pd.DataFrame(
            [
                {
                    "Ticker": sc["ticker"],
                    "Setor": sc["setor_besst"],
                    "MS": fmt_pct(sc["margem_seguranca"]),
                    "MS norm": fmt_num(sc["ms_norm"], 4),
                    "Gap norm": fmt_num(sc["gap_norm"], 4),
                    "Cobertura": fmt_num(sc["cobertura"], 4),
                    "Score S_i": fmt_num(sc["score"], 4),
                    "Meses Habituais": ", ".join(
                        NOMES_MESES[m - 1] for m in sc.get("meses_habituais", [])
                    )
                    or "—",
                }
                for sc in scores
            ]
        )
        st.dataframe(df_scores, use_container_width=True, hide_index=True)
