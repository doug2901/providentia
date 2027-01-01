"""Tela 5 — Auditoria Trimestral (RN-26), Extraordinários (RN-08), Config/NTN-B e ETL."""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from typing import Any

import pandas as pd
import streamlit as st

from src.ui.api_client import ApiError, ProvidentiaApiClient
from src.ui.formatting import fmt_brl, fmt_num, fmt_pct, to_decimal

FLAGS_QUARENTENA: list[tuple[str, str]] = [
    ("salto_abrupto_inadimplencia", "Salto abrupto de inadimplência (RN-17 Bancos)"),
    ("concessao_sem_plano_renovacao", "Concessão sem plano de renovação (RN-19 Energia)"),
    ("dividendo_via_aumento_divida", "Dividendo pago via aumento de dívida (RN-19 Energia)"),
    ("intervencao_politica_tarifa", "Intervenção política na tarifa (RN-21 Saneamento)"),
    ("risco_caducidade_contrato", "Risco de caducidade de contrato (RN-21 Saneamento)"),
    ("perda_canal_exclusivo", "Perda de canal exclusivo (RN-23 Seguros)"),
    ("fato_relevante_destrutivo", "Fato relevante destrutivo (RN-26 Universal)"),
]


def _prioridade_auditoria(ativo: dict[str, Any]) -> tuple[int, int]:
    dias = ativo.get("dias_sem_auditoria")
    if dias is None:
        return (0, -99999)
    if dias > 100:
        return (1, -int(dias))
    if dias >= 80:
        return (2, -int(dias))
    return (3, -int(dias))


def _status_prazo(dias: int | None) -> str:
    if dias is None:
        return "🔴 Nunca revisado"
    if dias > 100:
        return f"🔴 Vencido ({dias}d)"
    if dias >= 80:
        return f"🟡 Atenção ({dias}d)"
    return f"🟢 Em dia ({dias}d)"


def _render_aba_revisao(client: ProvidentiaApiClient) -> None:
    try:
        ativos = client.listar_ativos(apenas_monitorados=True)
    except ApiError as exc:
        st.error(f"Erro ao carregar ativos: {exc.detail}")
        return

    if not ativos:
        st.info("Nenhum ativo monitorado cadastrado.")
        return

    fila = sorted(ativos, key=_prioridade_auditoria)
    df_fila = pd.DataFrame(
        [
            {
                "Prazo (RN-26)": _status_prazo(a.get("dias_sem_auditoria")),
                "Ticker": a["ticker"],
                "Setor": a["setor_besst"],
                "Tese Ativa": "Sim" if a["tese_ativa"] else "Não",
                "Última Auditoria": a["data_ultima_auditoria_manual"] or "—",
                "Estado": a["estado"],
            }
            for a in fila
        ]
    )
    st.dataframe(df_fila, use_container_width=True, hide_index=True)

    tickers = [str(a["ticker"]) for a in fila]
    ticker_sel = st.selectbox("Ativo para revisar", tickers, key="aud_ticker_sel")

    with st.form("form_auditoria_manual"):
        c1, c2 = st.columns(2)
        data_aud = c1.date_input("Data da Auditoria", value=date.today())
        tese_ativa = c2.checkbox("Tese de investimento continua ativa", value=True)

        st.markdown("**Checklist de Gatilhos Qualitativos (Quarentena)**")
        flags_vals: dict[str, bool] = {}
        f_cols = st.columns(2)
        for idx, (chave, rotulo) in enumerate(FLAGS_QUARENTENA):
            flags_vals[chave] = f_cols[idx % 2].checkbox(rotulo, value=False)

        override_raw = st.text_area(
            "Override de Métricas JSON (opcional)",
            value="{}",
            help='Ex.: {"indice_basileia": "0.145000", "prazo_medio_concessao_anos": "12.0"}',
        )
        observacoes = st.text_area("Observações do último release / fato relevante")
        salvar = st.form_submit_button("Registrar Auditoria Trimestral", type="primary")

    if salvar:
        try:
            override_dict = json.loads(override_raw.strip() or "{}")
            if not isinstance(override_dict, dict):
                st.error("Override de Métricas deve ser um objeto JSON válido (ex.: {}).")
                return
        except json.JSONDecodeError as exc:
            st.error(f"JSON inválido em Override de Métricas: {exc}")
            return

        payload = {
            "data_auditoria": data_aud.isoformat(),
            "tese_ativa": tese_ativa,
            "flags_quarentena": flags_vals,
            "override_metricas": override_dict,
            "observacoes": observacoes.strip() or None,
        }
        try:
            client.registrar_auditoria(ticker_sel, payload)
            st.success(f"Auditoria registrada para {ticker_sel}. Janela de 100 dias renovada.")
            st.rerun()
        except ApiError as exc:
            st.error(f"Falha ao registrar auditoria: {exc.detail}")

    st.markdown(f"##### Histórico de Auditorias — {ticker_sel}")
    try:
        historico = client.listar_auditorias(ticker_sel)
    except ApiError as exc:
        st.error(f"Erro ao carregar histórico: {exc.detail}")
        return

    if not historico:
        st.info("Nenhuma auditoria registrada para este ativo.")
        return

    df_hist = pd.DataFrame(
        [
            {
                "Data": h["data_auditoria"],
                "Tese Ativa": "Sim" if h["tese_ativa"] else "Não",
                "Flags Ativas": ", ".join(
                    k for k, v in (h.get("flags_quarentena") or {}).items() if v
                )
                or "Nenhuma",
                "Overrides": json.dumps(h.get("override_metricas") or {}, ensure_ascii=False),
                "Observações": h.get("observacoes") or "",
            }
            for h in historico
        ]
    )
    st.dataframe(df_hist, use_container_width=True, hide_index=True)


def _render_aba_proventos(client: ProvidentiaApiClient) -> None:
    try:
        ativos = client.listar_ativos(apenas_monitorados=False)
    except ApiError as exc:
        st.error(f"Erro ao carregar ativos: {exc.detail}")
        return

    opcoes = ["TODOS", *[str(a["ticker"]) for a in ativos]]
    escolha = st.selectbox("Filtrar proventos por ticker", opcoes, key="prov_filtro")
    ticker = None if escolha == "TODOS" else escolha

    try:
        proventos = client.listar_proventos(ticker=ticker)
    except ApiError as exc:
        st.error(f"Erro ao carregar proventos: {exc.detail}")
        return

    if not proventos:
        st.info("Nenhum provento encontrado.")
        return

    df_prov = pd.DataFrame(
        [
            {
                "ID": p["id"],
                "Ticker": p["ticker"],
                "Tipo": p["tipo"],
                "Data-Com": p["data_com"],
                "Data Pag.": p["data_pagamento"],
                "Bruto Ajust.": fmt_brl(p["valor_bruto_ajustado"]),
                "Líq. Estim.": fmt_brl(p["valor_liquido_estimado"]),
                "Extraord.": "Sim" if p["eh_extraordinario"] else "Não",
                "Edit. Manual": "Sim" if p["editado_manualmente"] else "Não",
                "Motivo": p["motivo_extraordinario"] or "",
            }
            for p in proventos
        ]
    )
    st.dataframe(df_prov, use_container_width=True, hide_index=True)

    with st.form("form_extraordinario"):
        ids = [int(p["id"]) for p in proventos]
        c1, c2 = st.columns(2)
        prov_id = c1.selectbox("ID do Provento", ids)
        atual = next(p for p in proventos if int(p["id"]) == int(prov_id))
        eh_extra = c2.checkbox(
            "Marcar como extraordinário (RN-08)", value=bool(atual["eh_extraordinario"])
        )
        motivo = st.text_input(
            "Motivo", value=str(atual.get("motivo_extraordinario") or "")
        )
        gravar = st.form_submit_button("Salvar Classificação")

    if gravar:
        try:
            client.atualizar_provento(
                int(prov_id),
                {
                    "eh_extraordinario": eh_extra,
                    "motivo_extraordinario": motivo.strip() or None,
                },
            )
            st.success(f"Provento #{prov_id} atualizado (protegido contra sobrescrita do ETL).")
            st.rerun()
        except ApiError as exc:
            st.error(f"Erro ao atualizar provento: {exc.detail}")


def _render_aba_config_ntnb(client: ProvidentiaApiClient) -> None:
    try:
        ntnb = client.obter_ntnb()
        configs = client.listar_configuracoes()
    except ApiError as exc:
        st.error(f"Erro ao carregar configurações: {exc.detail}")
        return

    st.subheader("Taxa Real NTN-B (RN-14)")
    if ntnb:
        c1, c2, c3 = st.columns(3)
        c1.metric("Título", ntnb["titulo"])
        c2.metric("Taxa Real Anual", fmt_pct(ntnb["taxa_real_anual"]))
        c3.metric("Referência", f"{ntnb['data_referencia']} ({ntnb['fonte']})")
    else:
        st.info("Nenhuma taxa NTN-B cadastrada (o motor usa o piso Barsi de 6%).")

    with st.form("form_ntnb"):
        n1, n2, n3 = st.columns(3)
        titulo_default = str(ntnb["titulo"]) if ntnb else "Tesouro IPCA+ 2045"
        taxa_default = (
            float(to_decimal(ntnb["taxa_real_anual"]) or Decimal("0.065")) if ntnb else 0.065
        )
        dt_ntnb = n1.date_input("Data de Referência", value=date.today())
        titulo = n2.text_input("Título", value=titulo_default)
        taxa = n3.number_input(
            "Taxa Real (decimal, ex.: 0.065 = 6,5%)",
            0.0,
            1.0,
            taxa_default,
            0.001,
            format="%.4f",
        )
        salvar_ntnb = st.form_submit_button("Atualizar NTN-B")

    if salvar_ntnb:
        try:
            client.atualizar_ntnb(
                {
                    "data_referencia": dt_ntnb.isoformat(),
                    "titulo": titulo.strip(),
                    "taxa_real_anual": f"{taxa:.6f}",
                    "fonte": "manual",
                }
            )
            st.success("Taxa NTN-B atualizada.")
            st.rerun()
        except ApiError as exc:
            st.error(f"Erro ao atualizar NTN-B: {exc.detail}")

    st.divider()
    st.subheader("Parâmetros Globais (configuracao_global)")
    df_cfg = pd.DataFrame(
        [
            {
                "Chave": c["chave"],
                "Valor Numérico": fmt_num(c["valor_numerico"], 6),
                "Valor Texto": c["valor_texto"] or "—",
                "Descrição": c["descricao"],
            }
            for c in configs
        ]
    )
    st.dataframe(df_cfg, use_container_width=True, hide_index=True)

    with st.form("form_config"):
        chaves = [str(c["chave"]) for c in configs]
        chave_sel = st.selectbox("Parâmetro", chaves)
        cfg_atual = next(c for c in configs if c["chave"] == chave_sel)
        val_default = float(to_decimal(cfg_atual["valor_numerico"]) or Decimal("0"))
        novo_val = st.number_input(
            "Novo Valor Numérico", value=val_default, format="%.6f", step=0.005
        )
        salvar_cfg = st.form_submit_button("Salvar Parâmetro")

    if salvar_cfg:
        try:
            client.atualizar_configuracao(chave_sel, {"valor_numerico": f"{novo_val:.6f}"})
            st.success(f"Parâmetro '{chave_sel}' atualizado.")
            st.rerun()
        except ApiError as exc:
            st.error(f"Erro ao atualizar parâmetro: {exc.detail}")


def _render_aba_etl(client: ProvidentiaApiClient) -> None:
    st.subheader("Execução Sob Demanda")
    jobs_etl = [
        "health",
        "seed_demo",
        "diario",
        "ntnb",
        "mercado",
        "cvm",
        "setorial",
        "fundamentalista",
        "all",
    ]
    c_job, c_exec = st.columns([2, 1])
    job_sel = c_job.selectbox("Selecionar Job ETL", jobs_etl, key="etl_job_sel")
    c_exec.write("")
    if c_exec.button("▶️ Executar Job ETL", type="primary"):
        try:
            res = client.executar_etl(job_sel)
            if res["status"] == "SUCESSO":
                st.success(res["mensagem"])
            elif res["status"] == "PARCIAL":
                st.warning(res["mensagem"])
            else:
                st.error(res["mensagem"])
        except ApiError as exc:
            st.error(f"Falha no job {job_sel}: {exc.detail}")

    b1, b2, _ = st.columns([1, 1, 3])
    if b1.button("🩺 Executar Health Check"):
        try:
            res = client.executar_etl("health")
            st.success(res["mensagem"])
        except ApiError as exc:
            st.error(f"Falha no job health: {exc.detail}")

    if b2.button("🌱 Executar Seed BESST (idempotente)"):
        try:
            res = client.executar_etl("seed_demo")
            st.success(res["mensagem"])
        except ApiError as exc:
            st.error(f"Falha no job seed_demo: {exc.detail}")

    st.subheader("Histórico de Execuções")
    try:
        execucoes = client.listar_etl_status(limit=30)
    except ApiError as exc:
        st.error(f"Erro ao carregar status do ETL: {exc.detail}")
        return

    if not execucoes:
        st.info("Nenhuma execução ETL registrada ainda.")
        return

    df_etl = pd.DataFrame(
        [
            {
                "ID": e["id"],
                "Job": e["job_nome"],
                "Fonte": e["fonte"],
                "Status": e["status"],
                "Registros": e["registros_afetados"],
                "Iniciado Em": e["iniciado_em"],
                "Finalizado Em": e["finalizado_em"] or "—",
            }
            for e in execucoes
        ]
    )
    st.dataframe(df_etl, use_container_width=True, hide_index=True)


def render(client: ProvidentiaApiClient) -> None:
    st.title("🛡️ Auditoria Trimestral & Operação")
    st.caption("Trava de 100 dias (RN-26), curadoria de extraordinários (RN-08), parâmetros e ETL")

    tab_rev, tab_prov, tab_cfg, tab_etl = st.tabs(
        [
            "Revisão Trimestral (RN-26)",
            "Proventos & Extraordinários",
            "Parâmetros & NTN-B",
            "Operação ETL",
        ]
    )
    with tab_rev:
        _render_aba_revisao(client)
    with tab_prov:
        _render_aba_proventos(client)
    with tab_cfg:
        _render_aba_config_ntnb(client)
    with tab_etl:
        _render_aba_etl(client)
