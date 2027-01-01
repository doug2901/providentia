"""Dashboard v1 do Providentia — Streamlit desacoplado via HTTP (ADR-003)."""

from __future__ import annotations

import streamlit as st

from src.config import get_settings
from src.ui.api_client import ApiError, ProvidentiaApiClient
from src.ui.views import aporte, auditoria, calendario, carteira, radar

st.set_page_config(page_title="Providentia", page_icon="🏛️", layout="wide")


@st.cache_resource
def _get_api_client() -> ProvidentiaApiClient:
    return ProvidentiaApiClient(base_url=get_settings().api_base_url)


client = _get_api_client()

with st.sidebar:
    st.title("🏛️ Providentia")
    st.caption("Metodologia Barsi · BESST")
    try:
        client.readyz()
        st.success("API + PostgreSQL prontos", icon="✅")
    except (ApiError, Exception) as exc:  # noqa: BLE001
        st.error(f"API indisponível: {exc}", icon="❌")
    st.caption(f"Endpoint: `{client.base_url}`")


def _page_radar() -> None:
    radar.render(client)


def _page_aporte() -> None:
    aporte.render(client)


def _page_calendario() -> None:
    calendario.render(client)


def _page_carteira() -> None:
    carteira.render(client)


def _page_auditoria() -> None:
    auditoria.render(client)


pg = st.navigation(
    [
        st.Page(_page_radar, title="Radar BESST", icon="📡", url_path="radar", default=True),
        st.Page(_page_aporte, title="Aporte Mensal", icon="💰", url_path="aporte"),
        st.Page(_page_calendario, title="Calendário 12m", icon="📅", url_path="calendario"),
        st.Page(_page_carteira, title="Carteira", icon="💼", url_path="carteira"),
        st.Page(_page_auditoria, title="Auditoria & Operação", icon="🛡️", url_path="auditoria"),
    ]
)
pg.run()
