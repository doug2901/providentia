"""Tela 1 — Radar BESST (semáforo de estados, Preço-Teto e diagnóstico completo)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pandas as pd
import streamlit as st

from src.ui.api_client import ApiError, ProvidentiaApiClient
from src.ui.formatting import (
    NOMES_MESES,
    badge_estado,
    badge_nivel,
    fmt_brl,
    fmt_pct,
    to_decimal,
)

SETORES_BESST = ["BANCOS", "ENERGIA", "SANEAMENTO", "SEGUROS", "TELECOM"]
ESTADOS = [
    "APROVADO_APORTE",
    "AGUARDAR_PRECO",
    "BLOQUEADO_REVISAO",
    "QUARENTENA_REVISAO",
]
TIPOS_ACAO = ["ON", "PN", "UNIT"]


def _render_cards_resumo(
    ativos: list[dict[str, Any]],
    ntnb: dict[str, Any] | None,
    yield_piso: Decimal,
    spread: Decimal,
    yield_maximo: Decimal,
) -> None:
    contagem = {estado: 0 for estado in ESTADOS}
    for ativo in ativos:
        estado = str(ativo.get("estado", ""))
        contagem[estado] = contagem.get(estado, 0) + 1

    taxa_ntnb = to_decimal(ntnb["taxa_real_anual"]) if ntnb else None
    yield_alvo = max(yield_piso, taxa_ntnb + spread) if taxa_ntnb is not None else yield_piso
    if yield_maximo > Decimal("0"):
        yield_alvo = min(yield_alvo, yield_maximo)

    cols = st.columns(6)
    cols[0].metric("Ativos Monitorados", len(ativos))
    cols[1].metric("🟢 Aprovado", contagem["APROVADO_APORTE"])
    cols[2].metric("🟡 Aguardar Preço", contagem["AGUARDAR_PRECO"])
    cols[3].metric("🟠 Bloqueado 100d", contagem["BLOQUEADO_REVISAO"])
    cols[4].metric("🔴 Quarentena", contagem["QUARENTENA_REVISAO"])
    cols[5].metric(
        "Yield Alvo (RN-14)",
        fmt_pct(yield_alvo),
        help=f"NTN-B atual: {fmt_pct(taxa_ntnb)} ({ntnb['titulo'] if ntnb else 'não informada'})",
    )


def _render_diagnostico(client: ProvidentiaApiClient, ativos: list[dict[str, Any]]) -> None:
    st.subheader("Diagnóstico Completo (Funil Estágios 1 e 2)")
    tickers = [str(a["ticker"]) for a in ativos]
    col_sel, col_btn = st.columns([3, 1])
    with col_sel:
        ticker = st.selectbox("Selecione o ativo para detalhar", tickers, key="radar_ticker_det")
    with col_btn:
        st.write("")
        salvar_snap = st.button("💾 Salvar Snapshot", key="radar_salvar_snap")

    if not ticker:
        return

    try:
        analise = client.obter_analise(ticker, salvar_snapshot=salvar_snap)
    except ApiError as exc:
        st.error(f"Erro ao carregar análise de {ticker}: {exc.detail}")
        return

    if salvar_snap:
        st.success(f"Snapshot de avaliação salvo para {ticker}.")

    qual = analise["qualidade"]
    st.markdown(f"**{analise['ticker']} — {analise['nome']}** · {badge_estado(analise['estado'])}")

    q_cols = st.columns(6)
    q_cols[0].metric("Camada 1", "OK" if qual["elegivel_camada1"] else "Falhou")
    q_cols[1].metric("Sinal Verde Setor", "Sim" if qual["sinal_verde_setor"] else "Não")
    q_cols[2].metric("Quarentena", "Sim" if qual["quarentena"] else "Não")
    q_cols[3].metric("Bloq. Revisão", "Sim" if qual["bloqueado_revisao"] else "Não")
    q_cols[4].metric("Dado Ausente", "Sim" if qual["dados_ausentes"] else "Não")
    dias = qual["dias_sem_auditoria"]
    q_cols[5].metric("Dias s/ Auditoria", str(dias) if dias is not None else "Nunca")

    val = analise.get("valuation")
    if val is not None:
        st.markdown("##### Valuation & Filtros Anti-Extraordinários (RN-06 a RN-15)")
        v_cols = st.columns(6)
        v_cols[0].metric("DPA Base (5a)", fmt_brl(val["dpa_base"]))
        v_cols[1].metric("DPA Projetado", fmt_brl(val["dpa_proj"]))
        v_cols[2].metric("Yield Alvo", fmt_pct(val["yield_alvo"]))
        v_cols[3].metric("Preço-Teto", fmt_brl(val["preco_teto"]))
        v_cols[4].metric("Preço Atual", fmt_brl(val["preco_atual"]))
        v_cols[5].metric("Margem Segurança", fmt_pct(val["margem_seguranca"]))

        st.caption(
            f"IQR: Q1 = {fmt_brl(val['q1'])} · Q3 = {fmt_brl(val['q3'])} · "
            f"Limite Superior = {fmt_brl(val['limite_superior_iqr'])} · "
            f"Trava 110% LPA 12m aplicada: {'Sim' if val['trava_lpa_aplicada'] else 'Não'}"
        )

        serie = val.get("serie_anual") or []
        if serie:
            df_serie = pd.DataFrame(
                [
                    {
                        "Ano": row["ano"],
                        "Bruto Recorrente": fmt_brl(row["bruto_recorrente"]),
                        "Líquido Pré-Teto": fmt_brl(row["liquido_antes_teto"]),
                        "Pós-Payout (110%)": fmt_brl(row["liquido_pos_payout"]),
                        "Pós-IQR": fmt_brl(row["liquido_pos_iqr"]),
                        "Corte Payout": "Sim" if row["cortado_payout"] else "Não",
                        "Corte IQR": "Sim" if row["cortado_iqr"] else "Não",
                    }
                    for row in serie
                ]
            )
            st.dataframe(df_serie, use_container_width=True, hide_index=True)
    else:
        st.info("Valuation indisponível: cotação atual ou LPA 12m ainda não cadastrado.")

    st.markdown("##### Regras e Motivos")
    df_motivos = pd.DataFrame(
        [
            {
                "Regra": m["regra"],
                "Nível": badge_nivel(m["nivel"]),
                "Descrição": m["descricao"],
            }
            for m in analise.get("motivos", [])
        ]
    )
    st.dataframe(df_motivos, use_container_width=True, hide_index=True)


def _render_cadastro_edicao(client: ProvidentiaApiClient, ativos: list[dict[str, Any]]) -> None:
    with st.expander("➕ Cadastrar / Editar Ativo BESST"):
        aba_novo, aba_edit = st.tabs(["Cadastrar Novo Ativo", "Editar Ativo Existente"])

        with aba_novo, st.form("form_novo_ativo"):
            c1, c2, c3 = st.columns(3)
            ticker = c1.text_input("Ticker", placeholder="EX: EGIE3")
            nome = c2.text_input("Nome da Empresa", placeholder="Engie Brasil")
            setor = c3.selectbox("Setor BESST", SETORES_BESST)

            c4, c5, c6 = st.columns(3)
            tipo_acao = c4.selectbox("Tipo de Ação", TIPOS_ACAO)
            tag_along = c5.number_input("Tag Along (0 a 1)", 0.0, 1.0, 1.0, 0.05)
            peso_alvo = c6.number_input("Peso Alvo (0 a 0.20)", 0.0, 0.20, 0.10, 0.01)

            c7, c8 = st.columns(2)
            cnpj = c7.text_input("CNPJ (opcional)")
            subsegmento = c8.text_input("Subsegmento (ex.: TRANSMISSAO)")

            submitted = st.form_submit_button("Cadastrar Ativo")
            if submitted:
                payload = {
                    "ticker": ticker.strip().upper(),
                    "nome": nome.strip(),
                    "setor_besst": setor,
                    "tipo_acao": tipo_acao,
                    "tag_along": f"{tag_along:.6f}",
                    "peso_alvo": f"{peso_alvo:.6f}",
                    "cnpj": cnpj.strip() or None,
                    "subsegmento": subsegmento.strip() or None,
                }
                try:
                    client.criar_ativo(payload)
                    st.success(f"Ativo {payload['ticker']} cadastrado com sucesso.")
                    st.rerun()
                except ApiError as exc:
                    st.error(f"Falha ao cadastrar ativo: {exc.detail}")

        if ativos:
            with aba_edit, st.form("form_editar_ativo"):
                tickers = [str(a["ticker"]) for a in ativos]
                ticker_ed = st.selectbox("Ativo", tickers)
                atual = next(a for a in ativos if a["ticker"] == ticker_ed)

                c1, c2, c3 = st.columns(3)
                peso_val = float(to_decimal(atual["peso_alvo"]) or Decimal("0"))
                tag_val = float(to_decimal(atual["tag_along"]) or Decimal("1"))
                novo_peso = c1.number_input("Peso Alvo (0 a 0.20)", 0.0, 0.20, peso_val, 0.01)
                novo_tag = c2.number_input("Tag Along (0 a 1)", 0.0, 1.0, tag_val, 0.05)
                monitorado = c3.checkbox(
                    "Monitorado", value=bool(atual.get("ativo_monitorado", True))
                )
                novo_sub = st.text_input(
                    "Subsegmento", value=str(atual.get("subsegmento") or "")
                )

                salvar = st.form_submit_button("Atualizar Ativo")
                if salvar:
                    payload = {
                        "peso_alvo": f"{novo_peso:.6f}",
                        "tag_along": f"{novo_tag:.6f}",
                        "ativo_monitorado": monitorado,
                        "subsegmento": novo_sub.strip() or None,
                    }
                    try:
                        client.atualizar_ativo(ticker_ed, payload)
                        st.success(f"Ativo {ticker_ed} atualizado.")
                        st.rerun()
                    except ApiError as exc:
                        st.error(f"Falha ao atualizar ativo: {exc.detail}")


def _render_sugestao_12m(client: ProvidentiaApiClient) -> None:
    st.subheader("🎯 Carteira Barsi 12 Meses Sugerida (100% Privada — RN-34 / RN-35)")
    try:
        sug = client.obter_sugestao_carteira_12m()
    except ApiError as exc:
        st.warning(f"Não foi possível calcular sugestão de carteira 12m: {exc.detail}")
        return

    itens = sug.get("itens") or []
    if not itens:
        st.info("Ainda não há ativos privados elegíveis suficientes para sugerir a carteira.")
        return

    cobertos = sug.get("meses_cobertos") or []
    descobertos = sug.get("meses_descobertos") or []
    tem_ancora = bool(sug.get("tem_ancora_mensal"))

    s1, s2, s3, s4 = st.columns(4)
    s1.metric("Empresas Sugeridas", len(itens))
    s2.metric("Cobertura Anual", f"{len(cobertos)}/12 meses")
    s3.metric(
        "Âncora Mensal",
        "Ativa ✅" if tem_ancora else "Ausente ⚠️",
    )
    s4.metric(
        "Meses Descobertos",
        ", ".join(NOMES_MESES[m - 1] for m in descobertos) if descobertos else "Nenhum 🎉",
    )

    df_sug = pd.DataFrame(
        [
            {
                "Ticker": it["ticker"],
                "Setor": it["setor_besst"],
                "Papel": it["papel"],
                "Estado": badge_estado(it["estado"]),
                "Preço Atual": fmt_brl(it["preco_atual"]),
                "Preço-Teto": fmt_brl(it["preco_teto"]),
                "MS": fmt_pct(it["margem_seguranca"]),
                "Peso Sugerido": fmt_pct(it["peso_sugerido"]),
                "Meses Pag.": ", ".join(NOMES_MESES[m - 1] for m in it["meses_habituais"]) or "—",
            }
            for it in itens
        ]
    )
    st.dataframe(df_sug, use_container_width=True, hide_index=True)

    peso_reserva = to_decimal(sug.get("peso_reserva_selic")) or Decimal("0")
    if peso_reserva > Decimal("0"):
        st.info(
            f"Reserva complementar em Tesouro Selic / Caixa de Oportunidade: "
            f"**{fmt_pct(peso_reserva)}** (preserva o teto máximo de 20% por ativo da RN-27 "
            "enquanto houver menos de 5 empresas privadas elegíveis)."
        )

    if st.button("⚡ Aplicar Pesos-Alvo Sugeridos", key="btn_aplicar_pesos_12m"):
        try:
            client.aplicar_pesos_sugeridos()
            st.success("Pesos-alvo da carteira 12 meses aplicados com sucesso!")
            st.rerun()
        except ApiError as exc:
            st.error(f"Erro ao aplicar pesos sugeridos: {exc.detail}")


def render(client: ProvidentiaApiClient) -> None:
    st.title("📡 Radar BESST")
    st.caption(
        "Visão consolidada da Máquina de 4 Estados, Preço-Teto dinâmico e exclusão de estatais"
    )

    t1, t2 = st.columns(2)
    ocultar_estatais = t1.toggle("Ocultar empresas estatais (RN-34)", value=True)
    incluir_inativos = t2.toggle("Incluir ativos não monitorados", value=False)
    try:
        ativos = client.listar_ativos(
            apenas_monitorados=not incluir_inativos,
            incluir_estatais=not ocultar_estatais,
        )
        ntnb = client.obter_ntnb()
        configs = {c["chave"]: c for c in client.listar_configuracoes()}
    except ApiError as exc:
        st.error(f"Erro ao consultar API: {exc.detail}")
        return

    yield_piso = to_decimal(configs.get("yield_piso_barsi", {}).get("valor_numerico")) or Decimal(
        "0.06"
    )
    spread = to_decimal(configs.get("spread_risco_equity", {}).get("valor_numerico")) or Decimal(
        "0.01"
    )
    yield_maximo = to_decimal(
        configs.get("yield_alvo_maximo", {}).get("valor_numerico")
    ) or Decimal("0.08")

    _render_cards_resumo(ativos, ntnb, yield_piso, spread, yield_maximo)
    st.divider()
    _render_sugestao_12m(client)

    if not ativos:
        st.info("Nenhum ativo cadastrado. Use a aba Operação ETL para sincronizar a B3.")
        _render_cadastro_edicao(client, ativos)
        return

    st.divider()
    f1, f2 = st.columns(2)
    filtro_setores = f1.multiselect("Filtrar por Setor BESST", SETORES_BESST, default=SETORES_BESST)
    filtro_estados = f2.multiselect("Filtrar por Estado", ESTADOS, default=ESTADOS)

    filtrados = [
        a
        for a in ativos
        if a["setor_besst"] in filtro_setores and a["estado"] in filtro_estados
    ]

    df = pd.DataFrame(
        [
            {
                "Estado": badge_estado(a["estado"]),
                "Ticker": a["ticker"],
                "Empresa": a["nome"],
                "Controle": "🏛️ Estatal (RN-34)" if a.get("eh_estatal") else "Privada",
                "Setor": a["setor_besst"],
                "Preço Atual": fmt_brl(a["preco_atual"]),
                "Preço-Teto": fmt_brl(a["preco_teto"]),
                "DPA Proj.": fmt_brl(a["dpa_proj"]),
                "MS": fmt_pct(a["margem_seguranca"]),
                "Peso Alvo": fmt_pct(a["peso_alvo"]),
                "Dias s/ Rev.": (
                    str(a["dias_sem_auditoria"])
                    if a["dias_sem_auditoria"] is not None
                    else "Auto"
                ),
            }
            for a in filtrados
        ]
    )
    st.dataframe(df, use_container_width=True, hide_index=True)

    st.divider()
    _render_diagnostico(client, filtrados or ativos)
    st.divider()
    _render_cadastro_edicao(client, ativos)
