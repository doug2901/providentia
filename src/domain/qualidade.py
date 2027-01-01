"""Estágio 1 — Camada 1 (Elegibilidade Universal), Strategy BESST e Trava de Revisão."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Protocol

from src.domain.models import (
    ZERO,
    AtivoDados,
    IndicadorTrimestral,
    MotivoAvaliacao,
    NivelAlerta,
    ParametrosGlobais,
    ResultadoQualidade,
    SetorBESST,
    SubsegmentoEnergia,
    TendenciaPDD,
)


class AvaliadorSetorial(Protocol):
    """Strategy de validação fundamentalista para um setor BESST."""

    def avaliar(
        self,
        ativo: AtivoDados,
        trimestres_desc: list[IndicadorTrimestral],
    ) -> tuple[bool, bool, bool, list[MotivoAvaliacao]]:
        """Retorna ``(sinal_verde, quarentena, dados_ausentes, motivos)``."""
        ...


def _ordenar_trimestres_desc(
    indicadores: tuple[IndicadorTrimestral, ...],
) -> list[IndicadorTrimestral]:
    return sorted(indicadores, key=lambda item: (item.ano, item.trimestre), reverse=True)


def _verificar_camada_1(
    ativo: AtivoDados,
    params: ParametrosGlobais,
    data_ref: date,
) -> tuple[bool, list[MotivoAvaliacao]]:
    motivos: list[MotivoAvaliacao] = []
    elegivel = True

    # RN-01: Matriz BESST
    if ativo.setor_besst not in SetorBESST:
        elegivel = False
        motivos.append(
            MotivoAvaliacao(
                regra="RN-01",
                nivel=NivelAlerta.VERMELHO,
                descricao=f"Setor {ativo.setor_besst} fora da matriz BESST.",
            )
        )

    # RN-02: Lucro líquido recorrente positivo em >= 8 dos últimos 10 anos fechados
    anos_10 = range(data_ref.year - 10, data_ref.year)
    balancos_por_ano = {b.ano_fiscal: b for b in ativo.balancos_anuais}
    anos_lucrativos = sum(
        1
        for ano in anos_10
        if (b := balancos_por_ano.get(ano)) is not None
        and b.lucro_liquido_recorrente is not None
        and b.lucro_liquido_recorrente > ZERO
    )
    if anos_lucrativos < 8:
        elegivel = False
        motivos.append(
            MotivoAvaliacao(
                regra="RN-02",
                nivel=NivelAlerta.VERMELHO,
                descricao=(
                    f"Lucro recorrente positivo em {anos_lucrativos}/10 anos fechados "
                    "(mínimo exigido: 8)."
                ),
            )
        )

    # RN-03: Pagamento ininterrupto de dividendos/JCP nos últimos 5 anos fechados
    anos_5 = list(range(data_ref.year - 5, data_ref.year))
    anos_com_provento = {
        p.data_pagamento.year for p in ativo.proventos if p.valor_bruto_ajustado > ZERO
    }
    anos_faltantes = [ano for ano in anos_5 if ano not in anos_com_provento]
    if anos_faltantes:
        elegivel = False
        motivos.append(
            MotivoAvaliacao(
                regra="RN-03",
                nivel=NivelAlerta.VERMELHO,
                descricao=(
                    f"Sem proventos pagos nos anos fechados: {', '.join(map(str, anos_faltantes))}."
                ),
            )
        )

    # RN-04: Liquidez mínima (ADTV 21d >= R$ 5.000.000,00)
    if ativo.adtv_21d is None or ativo.adtv_21d < params.adtv_minimo:
        elegivel = False
        motivos.append(
            MotivoAvaliacao(
                regra="RN-04",
                nivel=NivelAlerta.VERMELHO,
                descricao=(
                    f"ADTV 21d ({ativo.adtv_21d}) abaixo do mínimo de R$ {params.adtv_minimo}."
                ),
            )
        )

    # RN-05: Governança (Tag Along >= 80%)
    if ativo.tag_along < params.tag_along_minimo:
        elegivel = False
        motivos.append(
            MotivoAvaliacao(
                regra="RN-05",
                nivel=NivelAlerta.VERMELHO,
                descricao=(
                    f"Tag Along ({ativo.tag_along}) inferior ao mínimo de "
                    f"{params.tag_along_minimo}."
                ),
            )
        )

    # RN-34: Exclusão estrita de empresas estatais
    if ativo.eh_estatal:
        elegivel = False
        motivos.append(
            MotivoAvaliacao(
                regra="RN-34",
                nivel=NivelAlerta.VERMELHO,
                descricao=(
                    "Empresa estatal ou sob controle governamental — "
                    "excluída pela política da carteira."
                ),
            )
        )

    if elegivel:
        motivos.append(
            MotivoAvaliacao(
                regra="CAMADA-1",
                nivel=NivelAlerta.VERDE,
                descricao="Aprovado em todos os filtros universais (RN-01 a RN-05 e RN-34).",
            )
        )
    return elegivel, motivos


class BancosStrategy:
    """Critérios fundamentalistas de Bancos (RN-16 e RN-17)."""

    def avaliar(
        self,
        ativo: AtivoDados,
        trimestres_desc: list[IndicadorTrimestral],
    ) -> tuple[bool, bool, bool, list[MotivoAvaliacao]]:
        motivos: list[MotivoAvaliacao] = []
        quarentena = False

        if not trimestres_desc:
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-16",
                    nivel=NivelAlerta.DADO_AUSENTE,
                    descricao="Nenhum indicador trimestral disponível para Bancos.",
                )
            )
            return False, False, True, motivos

        atual = trimestres_desc[0]
        anterior = trimestres_desc[1] if len(trimestres_desc) > 1 else None

        faltantes = [
            nome
            for nome, valor in (
                ("roe", atual.roe),
                ("p_vp", atual.p_vp),
            )
            if valor is None
        ]
        if faltantes:
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-16",
                    nivel=NivelAlerta.DADO_AUSENTE,
                    descricao=(
                        f"Indicadores obrigatórios ausentes (Bancos): {', '.join(faltantes)}."
                    ),
                )
            )
            return False, False, True, motivos

        assert atual.roe is not None
        assert atual.p_vp is not None

        # RN-17: Gatilhos Vermelhos
        if (
            atual.roe < Decimal("0.10")
            and anterior is not None
            and anterior.roe is not None
            and anterior.roe < Decimal("0.10")
        ):
            quarentena = True
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-17",
                    nivel=NivelAlerta.VERMELHO,
                    descricao="ROE abaixo de 10% por 2 trimestres consecutivos.",
                )
            )
        if atual.indice_basileia is not None and atual.indice_basileia < Decimal("0.115"):
            quarentena = True
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-17",
                    nivel=NivelAlerta.VERMELHO,
                    descricao=f"Índice de Basileia crítico ({atual.indice_basileia} < 11,5%).",
                )
            )
        if ativo.flags_quarentena.salto_abrupto_inadimplencia:
            quarentena = True
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-17",
                    nivel=NivelAlerta.VERMELHO,
                    descricao="Salto abrupto de inadimplência sinalizado na auditoria.",
                )
            )

        if quarentena:
            return False, True, False, motivos

        # RN-16: Sinal Verde
        sinal_verde = True
        if atual.roe < Decimal("0.14"):
            sinal_verde = False
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-16",
                    nivel=NivelAlerta.ALERTA,
                    descricao=f"ROE ({atual.roe}) abaixo do sinal verde de 14%.",
                )
            )
        if atual.indice_basileia is None:
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-16",
                    nivel=NivelAlerta.ALERTA,
                    descricao="Índice de Basileia não informado (validar no release/auditoria).",
                )
            )
        elif atual.indice_basileia < Decimal("0.13"):
            sinal_verde = False
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-16",
                    nivel=NivelAlerta.ALERTA,
                    descricao=f"Basileia ({atual.indice_basileia}) abaixo do sinal verde de 13%.",
                )
            )
        pvp_ok = (
            atual.p_vp <= Decimal("1.5")
            or (atual.p_vp_media_5a is not None and atual.p_vp < atual.p_vp_media_5a)
            or (atual.p_vp > ZERO and (atual.roe / atual.p_vp) >= Decimal("0.10"))
        )
        if not pvp_ok:
            sinal_verde = False
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-16",
                    nivel=NivelAlerta.ALERTA,
                    descricao=(
                        f"P/VP ({atual.p_vp}) acima de 1,5x, acima da média 5a "
                        "e com ROE/P/VP < 10%."
                    ),
                )
            )
        if atual.pdd_tendencia == TendenciaPDD.CRESCENTE:
            sinal_verde = False
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-16",
                    nivel=NivelAlerta.ALERTA,
                    descricao="Tendência de PDD crescente (esperado estável ou decrescente).",
                )
            )

        if sinal_verde:
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-16",
                    nivel=NivelAlerta.VERDE,
                    descricao="Sinal verde completo em Bancos (ROE, Basileia, P/VP e PDD).",
                )
            )
        return sinal_verde, False, False, motivos


class EnergiaStrategy:
    """Critérios fundamentalistas de Energia Elétrica (RN-18 e RN-19)."""

    def avaliar(
        self,
        ativo: AtivoDados,
        trimestres_desc: list[IndicadorTrimestral],
    ) -> tuple[bool, bool, bool, list[MotivoAvaliacao]]:
        motivos: list[MotivoAvaliacao] = []
        quarentena = False

        if not trimestres_desc:
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-18",
                    nivel=NivelAlerta.DADO_AUSENTE,
                    descricao="Nenhum indicador trimestral disponível para Energia Elétrica.",
                )
            )
            return False, False, True, motivos

        atual = trimestres_desc[0]
        faltantes = [
            nome
            for nome, valor in (
                ("divida_liquida_ebitda", atual.divida_liquida_ebitda),
                ("margem_ebitda", atual.margem_ebitda),
            )
            if valor is None
        ]
        if faltantes:
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-18",
                    nivel=NivelAlerta.DADO_AUSENTE,
                    descricao=(
                        f"Indicadores obrigatórios ausentes (Energia): {', '.join(faltantes)}."
                    ),
                )
            )
            return False, False, True, motivos

        assert atual.divida_liquida_ebitda is not None
        assert atual.margem_ebitda is not None

        # RN-19: Gatilhos Vermelhos
        if atual.divida_liquida_ebitda > Decimal("4.0"):
            quarentena = True
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-19",
                    nivel=NivelAlerta.VERMELHO,
                    descricao=(
                        f"Dívida Líquida/EBITDA ({atual.divida_liquida_ebitda}x) superior a 4,0x."
                    ),
                )
            )
        if (
            atual.prazo_medio_concessao_anos is not None
            and atual.prazo_medio_concessao_anos < Decimal("4.0")
        ) or ativo.flags_quarentena.concessao_sem_plano_renovacao:
            quarentena = True
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-19",
                    nivel=NivelAlerta.VERMELHO,
                    descricao=(
                        "Vencimento crítico de concessões (< 4 anos ou sem plano de renovação)."
                    ),
                )
            )
        if (
            atual.dividendo_financiado_divida is True
            or ativo.flags_quarentena.dividendo_via_aumento_divida
        ):
            quarentena = True
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-19",
                    nivel=NivelAlerta.VERMELHO,
                    descricao="Pagamento de dividendos financiado via aumento de dívida.",
                )
            )

        if quarentena:
            return False, True, False, motivos

        # RN-18: Sinal Verde
        eh_transmissora = (ativo.subsegmento or "").upper() == SubsegmentoEnergia.TRANSMISSAO
        teto_divida = Decimal("3.8") if eh_transmissora else Decimal("3.5")
        piso_margem = Decimal("0.55") if eh_transmissora else Decimal("0.35")

        sinal_verde = True
        if atual.divida_liquida_ebitda > teto_divida:
            sinal_verde = False
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-18",
                    nivel=NivelAlerta.ALERTA,
                    descricao=(
                        f"Dívida Líquida/EBITDA ({atual.divida_liquida_ebitda}x) acima "
                        f"do sinal verde ({teto_divida}x)."
                    ),
                )
            )
        if atual.margem_ebitda < piso_margem:
            sinal_verde = False
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-18",
                    nivel=NivelAlerta.ALERTA,
                    descricao=(
                        f"Margem EBITDA ({atual.margem_ebitda}) abaixo do sinal verde "
                        f"({piso_margem})."
                    ),
                )
            )
        if atual.prazo_medio_concessao_anos is None:
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-18",
                    nivel=NivelAlerta.ALERTA,
                    descricao="Prazo médio de concessões não informado (validar na auditoria).",
                )
            )
        elif atual.prazo_medio_concessao_anos <= Decimal("8.0"):
            sinal_verde = False
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-18",
                    nivel=NivelAlerta.ALERTA,
                    descricao=(
                        f"Prazo médio de concessões ({atual.prazo_medio_concessao_anos} anos) "
                        "não supera 8 anos."
                    ),
                )
            )

        if sinal_verde:
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-18",
                    nivel=NivelAlerta.VERDE,
                    descricao="Sinal verde completo em Energia Elétrica.",
                )
            )
        return sinal_verde, False, False, motivos


class SaneamentoStrategy:
    """Critérios fundamentalistas de Saneamento (RN-20 e RN-21)."""

    def avaliar(
        self,
        ativo: AtivoDados,
        trimestres_desc: list[IndicadorTrimestral],
    ) -> tuple[bool, bool, bool, list[MotivoAvaliacao]]:
        motivos: list[MotivoAvaliacao] = []
        quarentena = False

        if not trimestres_desc:
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-20",
                    nivel=NivelAlerta.DADO_AUSENTE,
                    descricao="Nenhum indicador trimestral disponível para Saneamento.",
                )
            )
            return False, False, True, motivos

        atual = trimestres_desc[0]
        if atual.divida_liquida_ebitda is None:
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-20",
                    nivel=NivelAlerta.DADO_AUSENTE,
                    descricao=(
                        "Indicador obrigatório ausente (Saneamento): divida_liquida_ebitda."
                    ),
                )
            )
            return False, False, True, motivos

        # RN-21: Gatilhos Vermelhos
        if atual.divida_liquida_ebitda > Decimal("3.5"):
            quarentena = True
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-21",
                    nivel=NivelAlerta.VERMELHO,
                    descricao=(
                        f"Dívida Líquida/EBITDA ({atual.divida_liquida_ebitda}x) superior a 3,5x."
                    ),
                )
            )
        if (
            atual.reajuste_tarifario_regular is False
            or ativo.flags_quarentena.intervencao_politica_tarifa
        ):
            quarentena = True
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-21",
                    nivel=NivelAlerta.VERMELHO,
                    descricao="Intervenção política ou bloqueio de reajuste tarifário.",
                )
            )
        if ativo.flags_quarentena.risco_caducidade_contrato:
            quarentena = True
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-21",
                    nivel=NivelAlerta.VERMELHO,
                    descricao="Risco regulatório de caducidade de contratos sinalizado.",
                )
            )

        if quarentena:
            return False, True, False, motivos

        # RN-20: Sinal Verde
        sinal_verde = True
        if atual.divida_liquida_ebitda > Decimal("3.0"):
            sinal_verde = False
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-20",
                    nivel=NivelAlerta.ALERTA,
                    descricao=(
                        f"Dívida Líquida/EBITDA ({atual.divida_liquida_ebitda}x) acima de 3,0x."
                    ),
                )
            )
        if atual.reajuste_tarifario_regular is None:
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-20",
                    nivel=NivelAlerta.ALERTA,
                    descricao="Regularidade de reajuste tarifário não informada (validar no RI).",
                )
            )
        if atual.aderente_universalizacao is None:
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-20",
                    nivel=NivelAlerta.ALERTA,
                    descricao="Metas de universalização não informadas (validar na auditoria).",
                )
            )
        elif not atual.aderente_universalizacao:
            sinal_verde = False
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-20",
                    nivel=NivelAlerta.ALERTA,
                    descricao="Trajetória não aderente às metas de universalização.",
                )
            )

        if sinal_verde:
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-20",
                    nivel=NivelAlerta.VERDE,
                    descricao="Sinal verde completo em Saneamento.",
                )
            )
        return sinal_verde, False, False, motivos


class SegurosStrategy:
    """Critérios fundamentalistas de Seguros (RN-22 e RN-23)."""

    def avaliar(
        self,
        ativo: AtivoDados,
        trimestres_desc: list[IndicadorTrimestral],
    ) -> tuple[bool, bool, bool, list[MotivoAvaliacao]]:
        motivos: list[MotivoAvaliacao] = []
        quarentena = False

        if not trimestres_desc:
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-22",
                    nivel=NivelAlerta.DADO_AUSENTE,
                    descricao="Nenhum indicador trimestral disponível para Seguros.",
                )
            )
            return False, False, True, motivos

        atual = trimestres_desc[0]
        if atual.roe is None:
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-22",
                    nivel=NivelAlerta.DADO_AUSENTE,
                    descricao="Indicador obrigatório ausente (Seguros): roe.",
                )
            )
            return False, False, True, motivos

        # RN-23: Gatilhos Vermelhos
        if atual.indice_combinado is not None and atual.indice_combinado >= Decimal("1.00"):
            quarentena = True
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-23",
                    nivel=NivelAlerta.VERMELHO,
                    descricao=(
                        f"Índice Combinado ({atual.indice_combinado}) >= 100% (prejuízo técnico)."
                    ),
                )
            )
        if ativo.flags_quarentena.perda_canal_exclusivo:
            quarentena = True
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-23",
                    nivel=NivelAlerta.VERMELHO,
                    descricao="Perda de canal de distribuição exclusivo sinalizada.",
                )
            )

        if quarentena:
            return False, True, False, motivos

        # RN-22: Sinal Verde
        sinal_verde = True
        if atual.indice_combinado is None:
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-22",
                    nivel=NivelAlerta.ALERTA,
                    descricao="Índice Combinado não informado (validar no release/SUSEP).",
                )
            )
        elif atual.indice_combinado >= Decimal("0.85"):
            sinal_verde = False
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-22",
                    nivel=NivelAlerta.ALERTA,
                    descricao=f"Índice Combinado ({atual.indice_combinado}) não é inferior a 85%.",
                )
            )
        if atual.roe < Decimal("0.20"):
            sinal_verde = False
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-22",
                    nivel=NivelAlerta.ALERTA,
                    descricao=f"ROE ({atual.roe}) abaixo do sinal verde de 20%.",
                )
            )
        if atual.crescimento_real_premios is None:
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-22",
                    nivel=NivelAlerta.ALERTA,
                    descricao="Crescimento real de prêmios não informado (validar na auditoria).",
                )
            )
        elif atual.crescimento_real_premios <= ZERO:
            sinal_verde = False
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-22",
                    nivel=NivelAlerta.ALERTA,
                    descricao=(
                        f"Crescimento real de prêmios ({atual.crescimento_real_premios}) "
                        "não é positivo."
                    ),
                )
            )

        if sinal_verde:
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-22",
                    nivel=NivelAlerta.VERDE,
                    descricao="Sinal verde completo em Seguros.",
                )
            )
        return sinal_verde, False, False, motivos


class TelecomStrategy:
    """Critérios fundamentalistas de Telecomunicações (RN-24 e RN-25)."""

    def avaliar(
        self,
        ativo: AtivoDados,
        trimestres_desc: list[IndicadorTrimestral],
    ) -> tuple[bool, bool, bool, list[MotivoAvaliacao]]:
        motivos: list[MotivoAvaliacao] = []
        quarentena = False

        if not trimestres_desc:
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-24",
                    nivel=NivelAlerta.DADO_AUSENTE,
                    descricao="Nenhum indicador trimestral disponível para Telecomunicações.",
                )
            )
            return False, False, True, motivos

        atual = trimestres_desc[0]
        anterior = trimestres_desc[1] if len(trimestres_desc) > 1 else None
        faltantes = [
            nome
            for nome, valor in (
                ("divida_liquida_ebitda", atual.divida_liquida_ebitda),
                ("capex_receita", atual.capex_receita),
                ("fcl_12m", atual.fcl_12m),
                ("proventos_pagos_12m", atual.proventos_pagos_12m),
            )
            if valor is None
        ]
        if faltantes:
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-24",
                    nivel=NivelAlerta.DADO_AUSENTE,
                    descricao=(
                        f"Indicadores obrigatórios ausentes (Telecom): {', '.join(faltantes)}."
                    ),
                )
            )
            return False, False, True, motivos

        assert atual.divida_liquida_ebitda is not None
        assert atual.capex_receita is not None
        assert atual.fcl_12m is not None
        assert atual.proventos_pagos_12m is not None

        # RN-25: Gatilhos Vermelhos
        if atual.divida_liquida_ebitda > Decimal("3.0"):
            quarentena = True
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-25",
                    nivel=NivelAlerta.VERMELHO,
                    descricao=(
                        f"Dívida Líquida/EBITDA ({atual.divida_liquida_ebitda}x) superior a 3,0x."
                    ),
                )
            )
        if (
            atual.fcl_12m < ZERO
            and anterior is not None
            and anterior.fcl_12m is not None
            and anterior.fcl_12m < ZERO
        ):
            quarentena = True
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-25",
                    nivel=NivelAlerta.VERMELHO,
                    descricao="Fluxo de Caixa Livre (FCL) negativo recorrente (2 trimestres).",
                )
            )

        if quarentena:
            return False, True, False, motivos

        # RN-24: Sinal Verde
        sinal_verde = True
        if atual.divida_liquida_ebitda > Decimal("2.5"):
            sinal_verde = False
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-24",
                    nivel=NivelAlerta.ALERTA,
                    descricao=(
                        f"Dívida Líquida/EBITDA ({atual.divida_liquida_ebitda}x) acima de 2,5x."
                    ),
                )
            )
        if atual.capex_receita >= Decimal("0.18"):
            sinal_verde = False
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-24",
                    nivel=NivelAlerta.ALERTA,
                    descricao=f"CAPEX/Receita ({atual.capex_receita}) não é inferior a 18%.",
                )
            )
        if atual.fcl_12m <= ZERO or atual.fcl_12m < atual.proventos_pagos_12m:
            sinal_verde = False
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-24",
                    nivel=NivelAlerta.ALERTA,
                    descricao="FCL 12m não cobre 100% dos proventos pagos.",
                )
            )

        if sinal_verde:
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-24",
                    nivel=NivelAlerta.VERDE,
                    descricao="Sinal verde completo em Telecomunicações.",
                )
            )
        return sinal_verde, False, False, motivos


STRATEGIES_BESST: dict[SetorBESST, AvaliadorSetorial] = {
    SetorBESST.BANCOS: BancosStrategy(),
    SetorBESST.ENERGIA: EnergiaStrategy(),
    SetorBESST.SANEAMENTO: SaneamentoStrategy(),
    SetorBESST.SEGUROS: SegurosStrategy(),
    SetorBESST.TELECOM: TelecomStrategy(),
}


def avaliar_qualidade(
    ativo: AtivoDados,
    params: ParametrosGlobais,
    data_ref: date,
) -> ResultadoQualidade:
    """Executa Camada 1, Strategy BESST (Camada 2) e Trava Trimestral (Camada 3)."""
    elegivel_c1, motivos_c1 = _verificar_camada_1(ativo, params, data_ref)
    trimestres_desc = _ordenar_trimestres_desc(ativo.indicadores_trimestrais)

    strategy = STRATEGIES_BESST[ativo.setor_besst]
    sinal_verde, quarentena_setor, dados_ausentes, motivos_c2 = strategy.avaliar(
        ativo, trimestres_desc
    )

    motivos = [*motivos_c1, *motivos_c2]
    quarentena = quarentena_setor

    # Se já está em carteira e quebrou Camada 1, exige revisão de saída (Quarentena)
    if not elegivel_c1 and ativo.em_carteira:
        quarentena = True

    # RN-26: Tese ativa e Fato Relevante destrutivo
    if not ativo.tese_ativa or ativo.flags_quarentena.fato_relevante_destrutivo:
        quarentena = True
        motivos.append(
            MotivoAvaliacao(
                regra="RN-26",
                nivel=NivelAlerta.VERMELHO,
                descricao="Tese inativa ou fato relevante destrutivo registrado na auditoria.",
            )
        )

    # RN-26: Trava de Revisão Trimestral (> 100 dias)
    dias_sem_auditoria: int | None = None
    bloqueado_revisao = False
    if ativo.data_ultima_auditoria_manual is None:
        if ativo.em_carteira:
            bloqueado_revisao = True
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-26",
                    nivel=NivelAlerta.ALERTA,
                    descricao="Ativo em carteira sem auditoria manual registrada.",
                )
            )
        else:
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-26",
                    nivel=NivelAlerta.ALERTA,
                    descricao=(
                        "Triagem quantitativa automática (recomenda-se revisar o RI "
                        "ao incluir na carteira)."
                    ),
                )
            )
    else:
        dias_sem_auditoria = (data_ref - ativo.data_ultima_auditoria_manual).days
        if dias_sem_auditoria > params.dias_max_auditoria:
            bloqueado_revisao = True
            motivos.append(
                MotivoAvaliacao(
                    regra="RN-26",
                    nivel=NivelAlerta.ALERTA,
                    descricao=(
                        f"Revisão trimestral vencida ({dias_sem_auditoria} dias > "
                        f"{params.dias_max_auditoria} dias)."
                    ),
                )
            )

    return ResultadoQualidade(
        elegivel_camada1=elegivel_c1,
        sinal_verde_setor=sinal_verde,
        quarentena=quarentena,
        bloqueado_revisao=bloqueado_revisao,
        dados_ausentes=dados_ausentes,
        dias_sem_auditoria=dias_sem_auditoria,
        motivos=tuple(motivos),
    )
