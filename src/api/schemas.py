"""DTOs Pydantic v2 da API REST do Providentia (Decimal serializado como string)."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, PlainSerializer

from src.domain.models import (
    EstadoAtivo,
    NivelAlerta,
    SetorBESST,
    TipoAcao,
    TipoProvento,
)
from src.repository.carteira_repo import TipoEventoCarteira

DecimalStr = Annotated[Decimal, PlainSerializer(lambda v: str(v), return_type=str)]


# --- Configurações e Macro NTN-B ---


class ConfiguracaoResponse(BaseModel):
    chave: str
    valor_numerico: DecimalStr | None
    valor_texto: str | None
    descricao: str
    atualizado_em: datetime


class ConfiguracaoUpdateRequest(BaseModel):
    valor_numerico: Decimal | None = None
    valor_texto: str | None = None


class MacroNTNBResponse(BaseModel):
    data_referencia: date
    titulo: str
    taxa_real_anual: DecimalStr
    fonte: str
    coletado_em: datetime


class MacroNTNBUpdateRequest(BaseModel):
    data_referencia: date
    titulo: str = Field(min_length=3, max_length=64)
    taxa_real_anual: Decimal = Field(ge=Decimal("0"), le=Decimal("1"))
    fonte: str = Field(default="manual", min_length=2, max_length=32)


# --- Ativos, Diagnóstico e Auditoria ---


class AtivoCreateRequest(BaseModel):
    ticker: str = Field(min_length=4, max_length=16)
    nome: str = Field(min_length=2, max_length=120)
    setor_besst: SetorBESST
    tipo_acao: TipoAcao
    tag_along: Decimal = Field(ge=Decimal("0"), le=Decimal("1"))
    peso_alvo: Decimal = Field(default=Decimal("0"), ge=Decimal("0"), le=Decimal("0.200000"))
    cnpj: str | None = Field(default=None, max_length=18)
    subsegmento: str | None = Field(default=None, max_length=32)
    eh_estatal: bool = False
    ativo_monitorado: bool = True


class AtivoUpdateRequest(BaseModel):
    peso_alvo: Decimal | None = Field(default=None, ge=Decimal("0"), le=Decimal("0.200000"))
    subsegmento: str | None = Field(default=None, max_length=32)
    tag_along: Decimal | None = Field(default=None, ge=Decimal("0"), le=Decimal("1"))
    eh_estatal: bool | None = None
    ativo_monitorado: bool | None = None
    cnpj: str | None = Field(default=None, max_length=18)


class MotivoResponse(BaseModel):
    regra: str
    nivel: NivelAlerta
    descricao: str


class AtivoRadarResponse(BaseModel):
    ticker: str
    cnpj: str | None
    nome: str
    setor_besst: SetorBESST
    subsegmento: str | None
    tipo_acao: TipoAcao
    tag_along: DecimalStr
    peso_alvo: DecimalStr
    eh_estatal: bool
    ativo_monitorado: bool
    tese_ativa: bool
    data_ultima_auditoria_manual: date | None
    dias_sem_auditoria: int | None
    estado: EstadoAtivo
    preco_atual: DecimalStr | None
    preco_teto: DecimalStr | None
    dpa_proj: DecimalStr | None
    yield_alvo: DecimalStr | None
    margem_seguranca: DecimalStr | None


class DetalheAnoValuationResponse(BaseModel):
    ano: int
    bruto_recorrente: DecimalStr
    liquido_antes_teto: DecimalStr
    liquido_pos_payout: DecimalStr
    liquido_pos_iqr: DecimalStr
    cortado_payout: bool
    cortado_iqr: bool


class ValuationResponse(BaseModel):
    dpa_base: DecimalStr
    dpa_proj: DecimalStr
    yield_alvo: DecimalStr
    preco_teto: DecimalStr
    preco_atual: DecimalStr
    margem_seguranca: DecimalStr
    q1: DecimalStr
    q3: DecimalStr
    limite_superior_iqr: DecimalStr
    trava_lpa_aplicada: bool
    serie_anual: list[DetalheAnoValuationResponse]


class QualidadeResponse(BaseModel):
    elegivel_camada1: bool
    sinal_verde_setor: bool
    quarentena: bool
    bloqueado_revisao: bool
    dados_ausentes: bool
    dias_sem_auditoria: int | None


class AnaliseCompletaResponse(BaseModel):
    ticker: str
    nome: str
    setor_besst: SetorBESST
    eh_estatal: bool
    estado: EstadoAtivo
    qualidade: QualidadeResponse
    valuation: ValuationResponse | None
    motivos: list[MotivoResponse]


class FlagsQuarentenaPayload(BaseModel):
    salto_abrupto_inadimplencia: bool = False
    concessao_sem_plano_renovacao: bool = False
    dividendo_via_aumento_divida: bool = False
    intervencao_politica_tarifa: bool = False
    risco_caducidade_contrato: bool = False
    perda_canal_exclusivo: bool = False
    fato_relevante_destrutivo: bool = False


class AuditoriaCreateRequest(BaseModel):
    data_auditoria: date | None = None
    tese_ativa: bool = True
    flags_quarentena: FlagsQuarentenaPayload = Field(default_factory=FlagsQuarentenaPayload)
    override_metricas: dict[str, Any] = Field(default_factory=dict)
    observacoes: str | None = None


class AuditoriaResponse(BaseModel):
    id: int
    ativo_id: int
    data_auditoria: date
    tese_ativa: bool
    flags_quarentena: dict[str, bool]
    override_metricas: dict[str, Any]
    observacoes: str | None
    criado_em: datetime


# --- Proventos e Calendário ---


class ProventoResponse(BaseModel):
    id: int
    ticker: str
    tipo: TipoProvento
    data_com: date
    data_pagamento: date
    valor_bruto_ajustado: DecimalStr
    valor_liquido_estimado: DecimalStr
    valor_bruto_original: DecimalStr | None
    fator_ajuste: DecimalStr
    eh_extraordinario: bool
    motivo_extraordinario: str | None
    editado_manualmente: bool
    fonte: str
    atualizado_em: datetime


class ProventoUpdateRequest(BaseModel):
    eh_extraordinario: bool
    motivo_extraordinario: str | None = None


class ItemCalendarioResponse(BaseModel):
    ticker: str
    nome: str
    setor_besst: SetorBESST
    em_carteira: bool
    meses_habituais: list[int]


class CalendarioDividendosResponse(BaseModel):
    ano_referencia: int
    itens: list[ItemCalendarioResponse]
    meses_cobertos_carteira: list[int]
    meses_descobertos_carteira: list[int]
    tem_ancora_mensal: bool


# --- Carteira (Livro de Lançamentos) ---


class PosicaoCarteiraResponse(BaseModel):
    ticker: str
    setor_besst: SetorBESST
    quantidade: DecimalStr
    preco_atual: DecimalStr
    valor_atual: DecimalStr
    peso_alvo: DecimalStr


class ResumoCarteiraResponse(BaseModel):
    data_referencia: date
    posicoes: list[PosicaoCarteiraResponse]
    patrimonio_acoes: DecimalStr
    saldo_caixa_selic: DecimalStr
    patrimonio_total: DecimalStr
    dividendos_mes_anterior: DecimalStr
    pesos_por_ativo: dict[str, DecimalStr]
    pesos_por_setor: dict[str, DecimalStr]
    alertas_concentracao: list[str]


class LancamentoCreateRequest(BaseModel):
    ticker: str | None = None
    data_evento: date
    tipo_evento: TipoEventoCarteira
    quantidade: Decimal = Field(default=Decimal("0"), ge=Decimal("0"))
    preco_unitario: Decimal = Field(default=Decimal("0"), ge=Decimal("0"))
    valor_total: Decimal = Field(default=Decimal("0"), ge=Decimal("0"))
    fator_evento: Decimal | None = Field(default=None, gt=Decimal("0"))
    observacao: str | None = None


class LancamentoResponse(BaseModel):
    id: int
    ticker: str | None
    data_evento: date
    tipo_evento: TipoEventoCarteira
    quantidade: DecimalStr
    preco_unitario: DecimalStr
    valor_total: DecimalStr
    fator_evento: DecimalStr | None
    observacao: str | None
    criado_em: datetime


# --- Alocação Mensal ---


class SimulacaoAporteRequest(BaseModel):
    aporte_novo: Decimal = Field(ge=Decimal("0"))
    somar_dividendos_mes_anterior: bool = True
    usar_caixa_selic: bool = False
    data_referencia: date | None = None


class CandidatoScoreResponse(BaseModel):
    ticker: str
    setor_besst: SetorBESST
    margem_seguranca: DecimalStr
    ms_norm: DecimalStr
    gap_norm: DecimalStr
    cobertura: DecimalStr
    score: DecimalStr
    meses_habituais: list[int]


class ItemAporteResponse(BaseModel):
    ticker: str
    setor_besst: SetorBESST
    preco_atual: DecimalStr
    quantidade_comprar: int
    valor_alocado: DecimalStr
    score: DecimalStr
    limitado_por_teto: bool


class PlanoAporteResponse(BaseModel):
    valor_disponivel: DecimalStr
    destino_selic_total: bool
    itens: list[ItemAporteResponse]
    valor_em_acoes: DecimalStr
    valor_caixa_selic: DecimalStr
    meses_descobertos: list[int]
    scores: list[CandidatoScoreResponse]
    motivo: str


class ItemSugestaoCarteiraResponse(BaseModel):
    ticker: str
    setor_besst: SetorBESST
    estado: EstadoAtivo
    preco_atual: DecimalStr
    preco_teto: DecimalStr
    margem_seguranca: DecimalStr
    meses_habituais: list[int]
    peso_sugerido: DecimalStr
    papel: str


class SugestaoCarteira12MesesResponse(BaseModel):
    itens: list[ItemSugestaoCarteiraResponse]
    meses_cobertos: list[int]
    meses_descobertos: list[int]
    tem_ancora_mensal: bool
    peso_reserva_selic: DecimalStr


# --- ETL ---


class EtlExecutarRequest(BaseModel):
    job: Literal[
        "health",
        "seed_demo",
        "sync_real",
        "ntnb",
        "mercado",
        "cvm",
        "setorial",
        "diario",
        "fundamentalista",
        "all",
    ] = "sync_real"


class EtlExecutarResponse(BaseModel):
    job: str
    status: str
    registros_afetados: int
    mensagem: str


class EtlExecucaoResponse(BaseModel):
    id: int
    job_nome: str
    fonte: str
    iniciado_em: datetime
    finalizado_em: datetime | None
    status: str
    registros_afetados: int
    erro_detalhe: dict[str, Any] | None
