"""Seed BESST idempotente (RN-32) para operação local e demonstração do motor."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from src.domain.models import (
    IndicadorTrimestral,
    SetorBESST,
    TendenciaPDD,
    TipoAcao,
    TipoProvento,
)
from src.repository.ativos_repo import (
    criar_ativo,
    listar_auditorias,
    obter_ativo_por_ticker,
    registrar_auditoria,
    upsert_balanco_anual,
    upsert_cotacao,
    upsert_indicador_trimestral,
)
from src.repository.carteira_repo import (
    TipoEventoCarteira,
    criar_lancamento,
    listar_lancamentos,
)
from src.repository.config_repo import upsert_ntnb
from src.repository.etl_repo import finalizar_etl, registrar_inicio_etl
from src.repository.proventos_repo import upsert_provento

logger = logging.getLogger("providentia.etl.seed_demo")


@dataclass(frozen=True, slots=True)
class _AtivoSeed:
    ticker: str
    cnpj: str
    nome: str
    setor: SetorBESST
    subsegmento: str | None
    tipo_acao: TipoAcao
    tag_along: Decimal
    peso_alvo: Decimal
    preco: Decimal
    adtv_21d: Decimal
    lpa_anual: Decimal
    provento_anual: Decimal
    meses_pagamento: tuple[int, ...]
    tipo_provento: TipoProvento
    auditoria_vencida: bool
    incluir_extraordinario: bool
    indicador_atual: IndicadorTrimestral
    indicador_anterior: IndicadorTrimestral


def _construir_ativos_seed(ano_ref: int) -> list[_AtivoSeed]:
    ano_q1, tri_q1 = ano_ref - 1, 3
    ano_q0, tri_q0 = ano_ref - 1, 2

    return [
        _AtivoSeed(
            ticker="ITUB4",
            cnpj="60.872.504/0001-23",
            nome="Itaú Unibanco Holding",
            setor=SetorBESST.BANCOS,
            subsegmento="BANCO_MULTIPLE",
            tipo_acao=TipoAcao.PN,
            tag_along=Decimal("0.800000"),
            peso_alvo=Decimal("0.180000"),
            preco=Decimal("32.500000"),
            adtv_21d=Decimal("950000000.000000"),
            lpa_anual=Decimal("4.400000"),
            provento_anual=Decimal("3.000000"),
            meses_pagamento=tuple(range(1, 13)),
            tipo_provento=TipoProvento.JCP,
            auditoria_vencida=False,
            incluir_extraordinario=False,
            indicador_atual=IndicadorTrimestral(
                ano=ano_q1,
                trimestre=tri_q1,
                lpa_12m=Decimal("4.500000"),
                roe=Decimal("0.220000"),
                p_vp=Decimal("1.450000"),
                p_vp_media_5a=Decimal("1.600000"),
                indice_basileia=Decimal("0.155000"),
                inadimplencia_90d=Decimal("0.027000"),
                pdd_sobre_carteira=Decimal("0.032000"),
                pdd_tendencia=TendenciaPDD.ESTAVEL,
            ),
            indicador_anterior=IndicadorTrimestral(
                ano=ano_q0,
                trimestre=tri_q0,
                lpa_12m=Decimal("4.350000"),
                roe=Decimal("0.215000"),
                p_vp=Decimal("1.420000"),
                p_vp_media_5a=Decimal("1.600000"),
                indice_basileia=Decimal("0.153000"),
                inadimplencia_90d=Decimal("0.028000"),
                pdd_sobre_carteira=Decimal("0.033000"),
                pdd_tendencia=TendenciaPDD.ESTAVEL,
            ),
        ),
        _AtivoSeed(
            ticker="BBAS3",
            cnpj="00.000.000/0001-91",
            nome="Banco do Brasil",
            setor=SetorBESST.BANCOS,
            subsegmento="BANCO_MULTIPLE",
            tipo_acao=TipoAcao.ON,
            tag_along=Decimal("1.000000"),
            peso_alvo=Decimal("0.160000"),
            preco=Decimal("24.800000"),
            adtv_21d=Decimal("480000000.000000"),
            lpa_anual=Decimal("6.200000"),
            provento_anual=Decimal("2.650000"),
            meses_pagamento=(3, 6, 9, 12),
            tipo_provento=TipoProvento.DIVIDENDO,
            auditoria_vencida=False,
            incluir_extraordinario=False,
            indicador_atual=IndicadorTrimestral(
                ano=ano_q1,
                trimestre=tri_q1,
                lpa_12m=Decimal("6.300000"),
                roe=Decimal("0.210000"),
                p_vp=Decimal("0.880000"),
                p_vp_media_5a=Decimal("0.920000"),
                indice_basileia=Decimal("0.148000"),
                inadimplencia_90d=Decimal("0.031000"),
                pdd_sobre_carteira=Decimal("0.035000"),
                pdd_tendencia=TendenciaPDD.ESTAVEL,
            ),
            indicador_anterior=IndicadorTrimestral(
                ano=ano_q0,
                trimestre=tri_q0,
                lpa_12m=Decimal("6.150000"),
                roe=Decimal("0.205000"),
                p_vp=Decimal("0.860000"),
                p_vp_media_5a=Decimal("0.920000"),
                indice_basileia=Decimal("0.146000"),
                inadimplencia_90d=Decimal("0.032000"),
                pdd_sobre_carteira=Decimal("0.036000"),
                pdd_tendencia=TendenciaPDD.DECRESCENTE,
            ),
        ),
        _AtivoSeed(
            ticker="TAEE11",
            cnpj="07.859.971/0001-30",
            nome="Transmissora Aliança de Energia Elétrica",
            setor=SetorBESST.ENERGIA,
            subsegmento="TRANSMISSAO",
            tipo_acao=TipoAcao.UNIT,
            tag_along=Decimal("1.000000"),
            peso_alvo=Decimal("0.150000"),
            preco=Decimal("33.200000"),
            adtv_21d=Decimal("82000000.000000"),
            lpa_anual=Decimal("3.900000"),
            provento_anual=Decimal("3.400000"),
            meses_pagamento=(5, 8, 11),
            tipo_provento=TipoProvento.DIVIDENDO,
            auditoria_vencida=False,
            incluir_extraordinario=True,
            indicador_atual=IndicadorTrimestral(
                ano=ano_q1,
                trimestre=tri_q1,
                lpa_12m=Decimal("4.000000"),
                divida_liquida_ebitda=Decimal("3.300000"),
                margem_ebitda=Decimal("0.780000"),
                prazo_medio_concessao_anos=Decimal("11.500000"),
                dividendo_financiado_divida=False,
            ),
            indicador_anterior=IndicadorTrimestral(
                ano=ano_q0,
                trimestre=tri_q0,
                lpa_12m=Decimal("3.850000"),
                divida_liquida_ebitda=Decimal("3.350000"),
                margem_ebitda=Decimal("0.770000"),
                prazo_medio_concessao_anos=Decimal("11.800000"),
                dividendo_financiado_divida=False,
            ),
        ),
        _AtivoSeed(
            ticker="CPLE3",
            cnpj="76.483.817/0001-20",
            nome="Copel",
            setor=SetorBESST.ENERGIA,
            subsegmento="INTEGRADA",
            tipo_acao=TipoAcao.ON,
            tag_along=Decimal("1.000000"),
            peso_alvo=Decimal("0.120000"),
            preco=Decimal("9.800000"),
            adtv_21d=Decimal("64000000.000000"),
            lpa_anual=Decimal("1.100000"),
            provento_anual=Decimal("0.700000"),
            meses_pagamento=(4, 11),
            tipo_provento=TipoProvento.DIVIDENDO,
            auditoria_vencida=True,  # Exercita BLOQUEADO_REVISAO (RN-26)
            incluir_extraordinario=False,
            indicador_atual=IndicadorTrimestral(
                ano=ano_q1,
                trimestre=tri_q1,
                lpa_12m=Decimal("1.150000"),
                divida_liquida_ebitda=Decimal("2.400000"),
                margem_ebitda=Decimal("0.420000"),
                prazo_medio_concessao_anos=Decimal("14.000000"),
                dividendo_financiado_divida=False,
            ),
            indicador_anterior=IndicadorTrimestral(
                ano=ano_q0,
                trimestre=tri_q0,
                lpa_12m=Decimal("1.100000"),
                divida_liquida_ebitda=Decimal("2.450000"),
                margem_ebitda=Decimal("0.410000"),
                prazo_medio_concessao_anos=Decimal("14.200000"),
                dividendo_financiado_divida=False,
            ),
        ),
        _AtivoSeed(
            ticker="CXSE3",
            cnpj="22.543.331/0001-00",
            nome="Caixa Seguridade",
            setor=SetorBESST.SEGUROS,
            subsegmento="BANCASSURANCE",
            tipo_acao=TipoAcao.ON,
            tag_along=Decimal("1.000000"),
            peso_alvo=Decimal("0.150000"),
            preco=Decimal("14.900000"),
            adtv_21d=Decimal("92000000.000000"),
            lpa_anual=Decimal("1.350000"),
            provento_anual=Decimal("1.150000"),
            meses_pagamento=(2, 5, 8, 11),
            tipo_provento=TipoProvento.DIVIDENDO,
            auditoria_vencida=False,
            incluir_extraordinario=False,
            indicador_atual=IndicadorTrimestral(
                ano=ano_q1,
                trimestre=tri_q1,
                lpa_12m=Decimal("1.400000"),
                roe=Decimal("0.310000"),
                indice_combinado=Decimal("0.720000"),
                sinistralidade=Decimal("0.280000"),
                crescimento_real_premios=Decimal("0.080000"),
            ),
            indicador_anterior=IndicadorTrimestral(
                ano=ano_q0,
                trimestre=tri_q0,
                lpa_12m=Decimal("1.360000"),
                roe=Decimal("0.300000"),
                indice_combinado=Decimal("0.730000"),
                sinistralidade=Decimal("0.290000"),
                crescimento_real_premios=Decimal("0.075000"),
            ),
        ),
        _AtivoSeed(
            ticker="VIVT3",
            cnpj="02.558.157/0001-62",
            nome="Telefônica Brasil",
            setor=SetorBESST.TELECOM,
            subsegmento="TELECOM_INTEGRADA",
            tipo_acao=TipoAcao.ON,
            tag_along=Decimal("1.000000"),
            peso_alvo=Decimal("0.120000"),
            preco=Decimal("52.000000"),  # Acima do Preço-Teto -> AGUARDAR_PRECO
            adtv_21d=Decimal("155000000.000000"),
            lpa_anual=Decimal("3.600000"),
            provento_anual=Decimal("3.200000"),
            meses_pagamento=(4, 7, 10),
            tipo_provento=TipoProvento.JCP,
            auditoria_vencida=False,
            incluir_extraordinario=False,
            indicador_atual=IndicadorTrimestral(
                ano=ano_q1,
                trimestre=tri_q1,
                lpa_12m=Decimal("3.700000"),
                divida_liquida_ebitda=Decimal("1.650000"),
                capex_receita=Decimal("0.155000"),
                fcl_12m=Decimal("7200000000.000000"),
                proventos_pagos_12m=Decimal("5400000000.000000"),
                arpu=Decimal("60.500000"),
                churn=Decimal("0.011000"),
            ),
            indicador_anterior=IndicadorTrimestral(
                ano=ano_q0,
                trimestre=tri_q0,
                lpa_12m=Decimal("3.550000"),
                divida_liquida_ebitda=Decimal("1.700000"),
                capex_receita=Decimal("0.160000"),
                fcl_12m=Decimal("6900000000.000000"),
                proventos_pagos_12m=Decimal("5200000000.000000"),
                arpu=Decimal("59.800000"),
                churn=Decimal("0.011500"),
            ),
        ),
        _AtivoSeed(
            ticker="SAPR11",
            cnpj="76.484.013/0001-45",
            nome="Sanepar",
            setor=SetorBESST.SANEAMENTO,
            subsegmento="AGUA_ESGOTO",
            tipo_acao=TipoAcao.UNIT,
            tag_along=Decimal("1.000000"),
            peso_alvo=Decimal("0.120000"),
            preco=Decimal("26.500000"),
            adtv_21d=Decimal("41000000.000000"),
            lpa_anual=Decimal("4.800000"),
            provento_anual=Decimal("2.100000"),
            meses_pagamento=(6, 12),
            tipo_provento=TipoProvento.DIVIDENDO,
            auditoria_vencida=False,
            incluir_extraordinario=False,
            indicador_atual=IndicadorTrimestral(
                ano=ano_q1,
                trimestre=tri_q1,
                lpa_12m=Decimal("4.950000"),
                divida_liquida_ebitda=Decimal("1.900000"),
                indice_perdas_distribuicao=Decimal("0.330000"),
                reajuste_tarifario_regular=True,
                aderente_universalizacao=True,
            ),
            indicador_anterior=IndicadorTrimestral(
                ano=ano_q0,
                trimestre=tri_q0,
                lpa_12m=Decimal("4.800000"),
                divida_liquida_ebitda=Decimal("1.950000"),
                indice_perdas_distribuicao=Decimal("0.335000"),
                reajuste_tarifario_regular=True,
                aderente_universalizacao=True,
            ),
        ),
    ]


def executar_seed_demo(data_ref: date | None = None) -> int:
    """Popula dados BESST realistas de forma idempotente e registra em etl_execucao."""
    ref = data_ref if data_ref is not None else date.today()
    exec_id = registrar_inicio_etl(job_nome="seed_demo", fonte="seed_demo")
    registros = 0

    try:
        upsert_ntnb(
            data_referencia=ref,
            titulo="Tesouro IPCA+ 2045",
            taxa_real_anual=Decimal("0.065000"),
            fonte="seed_demo",
        )
        registros += 1

        ids_por_ticker: dict[str, int] = {}
        for item in _construir_ativos_seed(ref.year):
            ativo = obter_ativo_por_ticker(item.ticker)
            if ativo is None:
                ativo = criar_ativo(
                    ticker=item.ticker,
                    cnpj=item.cnpj,
                    nome=item.nome,
                    setor_besst=item.setor,
                    subsegmento=item.subsegmento,
                    tipo_acao=item.tipo_acao,
                    tag_along=item.tag_along,
                    peso_alvo=item.peso_alvo,
                    ativo_monitorado=True,
                )
                registros += 1
            ids_por_ticker[item.ticker] = ativo.id

            upsert_cotacao(
                ativo_id=ativo.id,
                data_pregao=ref,
                preco_fechamento=item.preco,
                adtv_21d=item.adtv_21d,
                fonte="seed_demo",
            )
            registros += 1

            for ano in range(ref.year - 10, ref.year):
                upsert_balanco_anual(
                    ativo_id=ativo.id,
                    ano_fiscal=ano,
                    lucro_liquido_recorrente=Decimal("1000000000.000000"),
                    lpa_recorrente=item.lpa_anual,
                    proventos_brutos_totais=None,
                    acoes_totais=None,
                    fonte="seed_demo",
                )
                registros += 1

            valor_parcela = (item.provento_anual / Decimal(len(item.meses_pagamento))).quantize(
                Decimal("0.000001")
            )
            for ano in range(ref.year - 5, ref.year):
                for mes in item.meses_pagamento:
                    data_com = date(ano, mes, 5)
                    data_pag = date(ano, mes, 20)
                    upsert_provento(
                        ativo_id=ativo.id,
                        tipo=item.tipo_provento,
                        data_com=data_com,
                        data_pagamento=data_pag,
                        valor_bruto_ajustado=valor_parcela,
                        valor_bruto_original=valor_parcela,
                        eh_extraordinario=False,
                        fonte="seed_demo",
                    )
                    registros += 1

            if item.incluir_extraordinario:
                upsert_provento(
                    ativo_id=ativo.id,
                    tipo=TipoProvento.DIVIDENDO,
                    data_com=date(ref.year - 1, 12, 10),
                    data_pagamento=date(ref.year - 1, 12, 22),
                    valor_bruto_ajustado=Decimal("2.500000"),
                    valor_bruto_original=Decimal("2.500000"),
                    eh_extraordinario=True,
                    motivo_extraordinario="Reversão de reserva extraordinária (RN-08).",
                    fonte="seed_demo",
                )
                registros += 1

            upsert_indicador_trimestral(
                ativo_id=ativo.id,
                indicador=item.indicador_anterior,
                data_referencia=date(item.indicador_anterior.ano, 6, 30),
                fonte_map={"seed": "seed_demo"},
            )
            upsert_indicador_trimestral(
                ativo_id=ativo.id,
                indicador=item.indicador_atual,
                data_referencia=date(item.indicador_atual.ano, 9, 30),
                fonte_map={"seed": "seed_demo"},
            )
            registros += 2

            if not listar_auditorias(ativo.id):
                data_auditoria = (
                    ref - timedelta(days=120)
                    if item.auditoria_vencida
                    else ref - timedelta(days=15)
                )
                registrar_auditoria(
                    ativo_id=ativo.id,
                    data_auditoria=data_auditoria,
                    tese_ativa=True,
                    flags_quarentena={},
                    override_metricas={},
                    observacoes=(
                        "Auditoria vencida para demonstração da trava RN-26."
                        if item.auditoria_vencida
                        else "Revisão trimestral seed_demo — tese preservada."
                    ),
                )
                registros += 1

        # Lançamentos iniciais somente se o livro estiver vazio (idempotência)
        if not listar_lancamentos(limit=1):
            mes_ant = (
                date(ref.year - 1, 12, 15)
                if ref.month == 1
                else date(ref.year, ref.month - 1, 15)
            )
            data_compra = ref - timedelta(days=90)
            lancamentos_iniciais = [
                (
                    TipoEventoCarteira.APORTE_CAIXA,
                    None,
                    data_compra - timedelta(days=5),
                    Decimal("0"),
                    Decimal("0"),
                    Decimal("25000.000000"),
                    "Aporte inicial no Caixa Selic (seed_demo).",
                ),
                (
                    TipoEventoCarteira.COMPRA,
                    ids_por_ticker["ITUB4"],
                    data_compra,
                    Decimal("200"),
                    Decimal("32.500000"),
                    Decimal("6500.000000"),
                    "Âncora mensal BESST (RN-32).",
                ),
                (
                    TipoEventoCarteira.COMPRA,
                    ids_por_ticker["BBAS3"],
                    data_compra,
                    Decimal("200"),
                    Decimal("24.800000"),
                    Decimal("4960.000000"),
                    "Acelerador trimestral Bancos.",
                ),
                (
                    TipoEventoCarteira.COMPRA,
                    ids_por_ticker["TAEE11"],
                    data_compra,
                    Decimal("150"),
                    Decimal("33.200000"),
                    Decimal("4980.000000"),
                    "Transmissora de energia (RN-18).",
                ),
                (
                    TipoEventoCarteira.COMPRA,
                    ids_por_ticker["CXSE3"],
                    data_compra,
                    Decimal("250"),
                    Decimal("14.900000"),
                    Decimal("3725.000000"),
                    "Seguros BESST.",
                ),
                (
                    TipoEventoCarteira.PROVENTO_CREDITADO,
                    ids_por_ticker["ITUB4"],
                    mes_ant,
                    Decimal("0"),
                    Decimal("0"),
                    Decimal("180.000000"),
                    "Dividendo/JCP mensal creditado (seed_demo).",
                ),
            ]
            for tipo, ativo_id, dt, qtd, preco, total, obs in lancamentos_iniciais:
                criar_lancamento(
                    data_evento=dt,
                    tipo_evento=tipo,
                    ativo_id=ativo_id,
                    quantidade=qtd,
                    preco_unitario=preco,
                    valor_total=total,
                    observacao=obs,
                )
                registros += 1

        finalizar_etl(exec_id, status="SUCESSO", registros_afetados=registros)
        logger.info("Seed BESST concluído com sucesso (%d registros processados).", registros)
        return registros
    except Exception as exc:
        finalizar_etl(
            exec_id,
            status="ERRO",
            registros_afetados=registros,
            erro_detalhe={"error": str(exc)},
        )
        raise
