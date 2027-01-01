"""Modelos, enums e tipos imutáveis do domínio puro do Providentia.

Toda aritmética financeira utiliza exclusivamente ``decimal.Decimal`` com
arredondamento ``ROUND_HALF_UP`` (nunca ``float``).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum

ZERO = Decimal("0")
ONE = Decimal("1")
SCALE_6 = Decimal("0.000001")
SCALE_2 = Decimal("0.01")


def quantize_6(value: Decimal) -> Decimal:
    return value.quantize(SCALE_6, rounding=ROUND_HALF_UP)


def quantize_2(value: Decimal) -> Decimal:
    return value.quantize(SCALE_2, rounding=ROUND_HALF_UP)


class SetorBESST(StrEnum):
    BANCOS = "BANCOS"
    ENERGIA = "ENERGIA"
    SANEAMENTO = "SANEAMENTO"
    SEGUROS = "SEGUROS"
    TELECOM = "TELECOM"


class SubsegmentoEnergia(StrEnum):
    TRANSMISSAO = "TRANSMISSAO"
    GERACAO = "GERACAO"
    DISTRIBUICAO = "DISTRIBUICAO"
    INTEGRADA = "INTEGRADA"


class TipoAcao(StrEnum):
    ON = "ON"
    PN = "PN"
    UNIT = "UNIT"


class TipoProvento(StrEnum):
    DIVIDENDO = "DIVIDENDO"
    JCP = "JCP"


class TendenciaPDD(StrEnum):
    ESTAVEL = "ESTAVEL"
    DECRESCENTE = "DECRESCENTE"
    CRESCENTE = "CRESCENTE"


class EstadoAtivo(StrEnum):
    APROVADO_APORTE = "APROVADO_APORTE"
    AGUARDAR_PRECO = "AGUARDAR_PRECO"
    BLOQUEADO_REVISAO = "BLOQUEADO_REVISAO"
    QUARENTENA_REVISAO = "QUARENTENA_REVISAO"


class NivelAlerta(StrEnum):
    VERDE = "VERDE"
    ALERTA = "ALERTA"
    VERMELHO = "VERMELHO"
    DADO_AUSENTE = "DADO_AUSENTE"


@dataclass(frozen=True, slots=True)
class ParametrosGlobais:
    aliquota_ir_jcp: Decimal = Decimal("0.175000")
    yield_piso_barsi: Decimal = Decimal("0.060000")
    spread_risco_equity: Decimal = Decimal("0.010000")
    yield_alvo_maximo: Decimal = Decimal("0.080000")
    adtv_minimo: Decimal = Decimal("5000000.000000")
    tag_along_minimo: Decimal = Decimal("0.800000")
    dias_max_auditoria: int = 100
    peso_max_ativo: Decimal = Decimal("0.200000")
    peso_max_setor: Decimal = Decimal("0.350000")
    max_ativos_aporte_mes: int = 2
    piso_mensal_dividendos: Decimal = Decimal("0.000000")


@dataclass(frozen=True, slots=True)
class FlagsQuarentena:
    salto_abrupto_inadimplencia: bool = False
    concessao_sem_plano_renovacao: bool = False
    dividendo_via_aumento_divida: bool = False
    intervencao_politica_tarifa: bool = False
    risco_caducidade_contrato: bool = False
    perda_canal_exclusivo: bool = False
    fato_relevante_destrutivo: bool = False


@dataclass(frozen=True, slots=True)
class ProventoEvento:
    tipo: TipoProvento
    data_com: date
    data_pagamento: date
    valor_bruto_ajustado: Decimal
    eh_extraordinario: bool = False


@dataclass(frozen=True, slots=True)
class BalancoAnual:
    ano_fiscal: int
    lucro_liquido_recorrente: Decimal | None
    lpa_recorrente: Decimal | None = None
    proventos_brutos_totais: Decimal | None = None
    acoes_totais: Decimal | None = None


@dataclass(frozen=True, slots=True)
class IndicadorTrimestral:
    ano: int
    trimestre: int
    lpa_12m: Decimal | None = None
    roe: Decimal | None = None
    p_vp: Decimal | None = None
    p_vp_media_5a: Decimal | None = None
    divida_liquida_ebitda: Decimal | None = None
    margem_ebitda: Decimal | None = None
    capex_receita: Decimal | None = None
    fcl_12m: Decimal | None = None
    proventos_pagos_12m: Decimal | None = None
    # Bancos (RN-16 / RN-17)
    indice_basileia: Decimal | None = None
    inadimplencia_90d: Decimal | None = None
    pdd_sobre_carteira: Decimal | None = None
    pdd_tendencia: TendenciaPDD | None = None
    # Energia Elétrica (RN-18 / RN-19)
    prazo_medio_concessao_anos: Decimal | None = None
    dividendo_financiado_divida: bool | None = None
    # Saneamento (RN-20 / RN-21)
    indice_perdas_distribuicao: Decimal | None = None
    reajuste_tarifario_regular: bool | None = None
    aderente_universalizacao: bool | None = None
    # Seguros (RN-22 / RN-23)
    indice_combinado: Decimal | None = None
    sinistralidade: Decimal | None = None
    crescimento_real_premios: Decimal | None = None
    # Telecomunicações (RN-24 / RN-25)
    arpu: Decimal | None = None
    churn: Decimal | None = None


@dataclass(frozen=True, slots=True)
class AtivoDados:
    ticker: str
    nome: str
    setor_besst: SetorBESST
    tipo_acao: TipoAcao
    tag_along: Decimal
    peso_alvo: Decimal
    subsegmento: str | None = None
    eh_estatal: bool = False
    em_carteira: bool = False
    tese_ativa: bool = True
    data_ultima_auditoria_manual: date | None = None
    preco_atual: Decimal | None = None
    adtv_21d: Decimal | None = None
    balancos_anuais: tuple[BalancoAnual, ...] = ()
    indicadores_trimestrais: tuple[IndicadorTrimestral, ...] = ()
    proventos: tuple[ProventoEvento, ...] = ()
    flags_quarentena: FlagsQuarentena = field(default_factory=FlagsQuarentena)


@dataclass(frozen=True, slots=True)
class MotivoAvaliacao:
    regra: str
    nivel: NivelAlerta
    descricao: str


@dataclass(frozen=True, slots=True)
class ResultadoQualidade:
    elegivel_camada1: bool
    sinal_verde_setor: bool
    quarentena: bool
    bloqueado_revisao: bool
    dados_ausentes: bool
    dias_sem_auditoria: int | None
    motivos: tuple[MotivoAvaliacao, ...]


@dataclass(frozen=True, slots=True)
class DetalheAnoValuation:
    ano: int
    bruto_recorrente: Decimal
    liquido_antes_teto: Decimal
    liquido_pos_payout: Decimal
    liquido_pos_iqr: Decimal
    cortado_payout: bool
    cortado_iqr: bool


@dataclass(frozen=True, slots=True)
class ResultadoValuation:
    dpa_base: Decimal
    dpa_proj: Decimal
    yield_alvo: Decimal
    preco_teto: Decimal
    preco_atual: Decimal
    margem_seguranca: Decimal
    q1: Decimal
    q3: Decimal
    limite_superior_iqr: Decimal
    trava_lpa_aplicada: bool
    serie_anual: tuple[DetalheAnoValuation, ...]


@dataclass(frozen=True, slots=True)
class AvaliacaoAtivo:
    ticker: str
    setor_besst: SetorBESST
    estado: EstadoAtivo
    qualidade: ResultadoQualidade
    valuation: ResultadoValuation | None
    motivos: tuple[MotivoAvaliacao, ...]


@dataclass(frozen=True, slots=True)
class PosicaoCarteira:
    ticker: str
    setor_besst: SetorBESST
    quantidade: Decimal
    preco_atual: Decimal
    peso_alvo: Decimal

    @property
    def valor_atual(self) -> Decimal:
        return quantize_6(self.quantidade * self.preco_atual)


@dataclass(frozen=True, slots=True)
class CandidatoScore:
    ticker: str
    setor_besst: SetorBESST
    margem_seguranca: Decimal
    ms_norm: Decimal
    gap_norm: Decimal
    cobertura: Decimal
    score: Decimal
    meses_habituais: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class ItemAporte:
    ticker: str
    setor_besst: SetorBESST
    preco_atual: Decimal
    quantidade_comprar: int
    valor_alocado: Decimal
    score: Decimal
    limitado_por_teto: bool


@dataclass(frozen=True, slots=True)
class PlanoAporte:
    valor_disponivel: Decimal
    destino_selic_total: bool
    itens: tuple[ItemAporte, ...]
    valor_em_acoes: Decimal
    valor_caixa_selic: Decimal
    meses_descobertos: tuple[int, ...]
    scores: tuple[CandidatoScore, ...]
    motivo: str


@dataclass(frozen=True, slots=True)
class ItemSugestaoCarteira:
    ticker: str
    setor_besst: SetorBESST
    estado: EstadoAtivo
    preco_atual: Decimal
    preco_teto: Decimal
    margem_seguranca: Decimal
    meses_habituais: tuple[int, ...]
    peso_sugerido: Decimal
    papel: str


@dataclass(frozen=True, slots=True)
class SugestaoCarteira12Meses:
    itens: tuple[ItemSugestaoCarteira, ...]
    meses_cobertos: tuple[int, ...]
    meses_descobertos: tuple[int, ...]
    tem_ancora_mensal: bool
    peso_reserva_selic: Decimal = Decimal("0.000000")
