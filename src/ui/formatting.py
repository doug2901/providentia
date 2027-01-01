"""Funções puras de formatação financeira (Decimal) e badges de estado para a UI."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

NOMES_MESES: tuple[str, ...] = (
    "Jan",
    "Fev",
    "Mar",
    "Abr",
    "Mai",
    "Jun",
    "Jul",
    "Ago",
    "Set",
    "Out",
    "Nov",
    "Dez",
)

_BADGES_ESTADO: dict[str, str] = {
    "APROVADO_APORTE": "🟢 APROVADO_APORTE",
    "AGUARDAR_PRECO": "🟡 AGUARDAR_PRECO",
    "BLOQUEADO_REVISAO": "🟠 BLOQUEADO_REVISAO",
    "QUARENTENA_REVISAO": "🔴 QUARENTENA_REVISAO",
}

_BADGES_NIVEL: dict[str, str] = {
    "VERDE": "🟢 VERDE",
    "ALERTA": "🟡 ALERTA",
    "VERMELHO": "🔴 VERMELHO",
    "DADO_AUSENTE": "⚪ DADO_AUSENTE",
}


def to_decimal(value: str | Decimal | int | None) -> Decimal | None:
    if value is None or value == "":
        return None
    if isinstance(value, Decimal):
        return value
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return None


def _formatar_ptbr(dec: Decimal, casas: int) -> str:
    quantizador = Decimal("1") if casas <= 0 else Decimal(f"1e-{casas}")
    arredondado = dec.quantize(quantizador, rounding=ROUND_HALF_UP)
    texto = f"{arredondado:,.{casas}f}"
    # Converte separador US (1,234.56) para pt-BR (1.234,56)
    return texto.replace(",", "_").replace(".", ",").replace("_", ".")


def fmt_brl(value: str | Decimal | int | None) -> str:
    dec = to_decimal(value)
    if dec is None:
        return "—"
    if dec < Decimal("0"):
        return f"-R$ {_formatar_ptbr(abs(dec), 2)}"
    return f"R$ {_formatar_ptbr(dec, 2)}"


def fmt_pct(value: str | Decimal | int | None, casas: int = 2) -> str:
    dec = to_decimal(value)
    if dec is None:
        return "—"
    return f"{_formatar_ptbr(dec * Decimal('100'), casas)}%"


def fmt_num(value: str | Decimal | int | None, casas: int = 2) -> str:
    dec = to_decimal(value)
    if dec is None:
        return "—"
    return _formatar_ptbr(dec, casas)


def badge_estado(estado: str) -> str:
    return _BADGES_ESTADO.get(estado, estado)


def badge_nivel(nivel: str) -> str:
    return _BADGES_NIVEL.get(nivel, nivel)
