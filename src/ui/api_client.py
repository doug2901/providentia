"""Cliente HTTP para a API FastAPI do Providentia (ADR-003 — UI desacoplada do banco)."""

from __future__ import annotations

from typing import Any

import httpx


class ApiError(RuntimeError):
    """Erro retornado pela API REST do Providentia."""

    def __init__(self, status_code: int, detail: str) -> None:
        self.status_code = status_code
        self.detail = detail
        super().__init__(f"HTTP {status_code}: {detail}")


class ProvidentiaApiClient:
    """Wrapper fino e tipado sobre os endpoints ``/api/v1/*``."""

    def __init__(
        self,
        base_url: str,
        timeout: float = 15.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._transport = transport

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
    ) -> Any:
        url = f"{self.base_url}{path}"
        with httpx.Client(timeout=self.timeout, transport=self._transport) as client:
            response = client.request(method, url, params=params, json=json)

        if response.status_code >= 400:
            detail: str
            try:
                body = response.json()
                detail = str(body.get("detail", response.text))
            except Exception:  # noqa: BLE001
                detail = response.text or response.reason_phrase
            raise ApiError(status_code=response.status_code, detail=detail)

        if response.status_code == 204 or not response.content:
            return None
        return response.json()

    # --- Probes ---

    def readyz(self) -> dict[str, Any]:
        result: dict[str, Any] = self._request("GET", "/readyz")
        return result

    # --- Ativos & Motor ---

    def listar_ativos(
        self,
        *,
        apenas_monitorados: bool = True,
        incluir_estatais: bool = True,
    ) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = self._request(
            "GET",
            "/api/v1/ativos",
            params={
                "apenas_monitorados": apenas_monitorados,
                "incluir_estatais": incluir_estatais,
            },
        )
        return result

    def criar_ativo(self, payload: dict[str, Any]) -> dict[str, Any]:
        result: dict[str, Any] = self._request("POST", "/api/v1/ativos", json=payload)
        return result

    def atualizar_ativo(self, ticker: str, payload: dict[str, Any]) -> dict[str, Any]:
        result: dict[str, Any] = self._request(
            "PATCH", f"/api/v1/ativos/{ticker.upper()}", json=payload
        )
        return result

    def obter_analise(
        self, ticker: str, *, salvar_snapshot: bool = False
    ) -> dict[str, Any]:
        result: dict[str, Any] = self._request(
            "GET",
            f"/api/v1/ativos/{ticker.upper()}/analise",
            params={"salvar_snapshot": salvar_snapshot},
        )
        return result

    def listar_auditorias(self, ticker: str) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = self._request(
            "GET", f"/api/v1/ativos/{ticker.upper()}/auditorias"
        )
        return result

    def registrar_auditoria(
        self, ticker: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        result: dict[str, Any] = self._request(
            "POST", f"/api/v1/ativos/{ticker.upper()}/auditorias", json=payload
        )
        return result

    # --- Proventos & Calendário ---

    def listar_proventos(self, *, ticker: str | None = None) -> list[dict[str, Any]]:
        params: dict[str, Any] | None = {"ticker": ticker} if ticker else None
        result: list[dict[str, Any]] = self._request(
            "GET", "/api/v1/proventos", params=params
        )
        return result

    def atualizar_provento(
        self, provento_id: int, payload: dict[str, Any]
    ) -> dict[str, Any]:
        result: dict[str, Any] = self._request(
            "PATCH", f"/api/v1/proventos/{provento_id}", json=payload
        )
        return result

    def obter_calendario(self) -> dict[str, Any]:
        result: dict[str, Any] = self._request("GET", "/api/v1/calendario-dividendos")
        return result

    # --- Carteira (Livro de Lançamentos) ---

    def obter_resumo_carteira(self) -> dict[str, Any]:
        result: dict[str, Any] = self._request("GET", "/api/v1/carteira/resumo")
        return result

    def listar_lancamentos(
        self, *, limit: int = 100, offset: int = 0
    ) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = self._request(
            "GET",
            "/api/v1/carteira/lancamentos",
            params={"limit": limit, "offset": offset},
        )
        return result

    def criar_lancamento(self, payload: dict[str, Any]) -> dict[str, Any]:
        result: dict[str, Any] = self._request(
            "POST", "/api/v1/carteira/lancamentos", json=payload
        )
        return result

    def deletar_lancamento(self, lancamento_id: int) -> None:
        self._request("DELETE", f"/api/v1/carteira/lancamentos/{lancamento_id}")

    # --- Alocação Mensal ---

    def simular_aporte(self, payload: dict[str, Any]) -> dict[str, Any]:
        result: dict[str, Any] = self._request(
            "POST", "/api/v1/alocacao/simular", json=payload
        )
        return result

    def obter_sugestao_carteira_12m(self) -> dict[str, Any]:
        result: dict[str, Any] = self._request(
            "GET", "/api/v1/alocacao/sugestao-carteira-12m"
        )
        return result

    def aplicar_pesos_sugeridos(self) -> dict[str, Any]:
        result: dict[str, Any] = self._request(
            "POST", "/api/v1/alocacao/aplicar-pesos-sugeridos"
        )
        return result

    # --- Configurações, Macro NTN-B & ETL ---

    def listar_configuracoes(self) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = self._request("GET", "/api/v1/configuracoes")
        return result

    def atualizar_configuracao(
        self, chave: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        result: dict[str, Any] = self._request(
            "PUT", f"/api/v1/configuracoes/{chave}", json=payload
        )
        return result

    def obter_ntnb(self) -> dict[str, Any] | None:
        result: dict[str, Any] | None = self._request("GET", "/api/v1/macro/ntnb")
        return result

    def atualizar_ntnb(self, payload: dict[str, Any]) -> dict[str, Any]:
        result: dict[str, Any] = self._request("PUT", "/api/v1/macro/ntnb", json=payload)
        return result

    def executar_etl(self, job: str) -> dict[str, Any]:
        result: dict[str, Any] = self._request(
            "POST", "/api/v1/etl/executar", json={"job": job}
        )
        return result

    def listar_etl_status(self, *, limit: int = 20) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = self._request(
            "GET", "/api/v1/etl/status", params={"limit": limit}
        )
        return result
