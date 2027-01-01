"""Utilitários base de coleta: retry HTTP, parsing Decimal, CNPJ e circuit breakers."""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Literal

import httpx

from src.config import get_settings

logger = logging.getLogger("providentia.etl.base")

StatusColeta = Literal["SUCESSO", "PARCIAL", "ERRO"]
_DIGITS_RE = re.compile(r"\D+")


@dataclass(frozen=True, slots=True)
class ResultadoColeta:
    job_nome: str
    fonte: str
    status: StatusColeta
    registros_afetados: int
    erros: tuple[str, ...] = ()


def normalizar_cnpj(cnpj: str | None) -> str:
    if not cnpj:
        return ""
    return _DIGITS_RE.sub("", cnpj)


def parse_decimal_ptbr(raw: str | int | float | Decimal | None) -> Decimal | None:
    """Converte strings numéricas pt-BR/US para Decimal com segurança (sem float)."""
    if raw is None:
        return None
    if isinstance(raw, Decimal):
        return raw if raw.is_finite() else None
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return Decimal(raw)
    if isinstance(raw, float):
        try:
            dec = Decimal(str(raw))
        except InvalidOperation:
            return None
        return dec if dec.is_finite() else None

    texto = raw.strip()
    if not texto or texto in {"-", "--", "N/A", "n/a", "NULL", "null"}:
        return None

    texto = texto.replace("R$", "").replace("%", "").replace(" ", "").replace("\xa0", "")
    # Heurística pt-BR vs US:
    # - Se tem "," e ".", o último separador é o decimal.
    # - Se tem apenas ",", assume vírgula decimal (pt-BR).
    if "," in texto and "." in texto:
        if texto.rfind(",") > texto.rfind("."):
            texto = texto.replace(".", "").replace(",", ".")
        else:
            texto = texto.replace(",", "")
    elif "," in texto:
        texto = texto.replace(",", ".")

    try:
        dec = Decimal(texto)
    except InvalidOperation:
        return None
    return dec if dec.is_finite() else None


def quantize_6(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)


def validar_taxa_ntnb(taxa: Decimal) -> bool:
    """Circuit breaker: rejeita taxa real NTN-B fora de [0%, 20%]."""
    return Decimal("0") <= taxa <= Decimal("0.200000")


def validar_variacao_preco(preco_novo: Decimal, preco_anterior: Decimal | None) -> bool:
    """Circuit breaker: rejeita preço <= 0 ou salto > 50% em 1 dia."""
    if preco_novo <= Decimal("0"):
        return False
    if preco_anterior is None or preco_anterior <= Decimal("0"):
        return True
    variacao = abs(preco_novo - preco_anterior) / preco_anterior
    return variacao <= Decimal("0.500000")


def http_get_with_retry(
    url: str,
    *,
    params: dict[str, str] | None = None,
    headers: dict[str, str] | None = None,
    timeout: float | None = None,
    retries: int = 3,
    backoff_seconds: float = 0.5,
    client: httpx.Client | None = None,
) -> httpx.Response:
    """Executa GET com timeout, User-Agent 12-Factor e retry exponencial em falhas 5xx/rede."""
    settings = get_settings()
    req_timeout = timeout if timeout is not None else float(settings.etl_timeout_seconds)
    req_headers = {"User-Agent": settings.etl_user_agent}
    if headers:
        req_headers.update(headers)

    owns_client = client is None
    http_client = client if client is not None else httpx.Client(timeout=req_timeout)
    last_error: Exception | None = None

    try:
        for tentativa in range(retries):
            try:
                response = http_client.get(
                    url,
                    params=params,
                    headers=req_headers,
                    timeout=req_timeout,
                    follow_redirects=True,
                )
                if response.status_code >= 500 and tentativa < retries - 1:
                    time.sleep(backoff_seconds * (2**tentativa))
                    continue
                response.raise_for_status()
                return response
            except (httpx.TransportError, httpx.TimeoutException) as exc:
                last_error = exc
                if tentativa < retries - 1:
                    time.sleep(backoff_seconds * (2**tentativa))
                    continue
                raise
            except httpx.HTTPStatusError as exc:
                last_error = exc
                if exc.response.status_code >= 500 and tentativa < retries - 1:
                    time.sleep(backoff_seconds * (2**tentativa))
                    continue
                raise
    finally:
        if owns_client:
            http_client.close()

    assert last_error is not None
    raise last_error
