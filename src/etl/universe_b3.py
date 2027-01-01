"""Catálogo automático BESST da B3 (empresas privadas + flag estatal RN-34)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from src.domain.models import SetorBESST, TipoAcao
from src.repository.ativos_repo import upsert_ativo_catalogo
from src.repository.etl_repo import finalizar_etl, registrar_inicio_etl


@dataclass(frozen=True, slots=True)
class AtivoCatalogoB3:
    ticker: str
    cnpj: str
    nome: str
    setor_besst: SetorBESST
    subsegmento: str
    tipo_acao: TipoAcao
    tag_along: Decimal
    eh_estatal: bool


# 29 tickers ativos e líquidos da B3 pertencentes à matriz BESST (22 privados + 7 estatais).
# Empresas estatais são sincronizadas com preços reais para transparência visual,
# porém reprovadas automaticamente pela regra RN-34.
CATALOGO_BESST_B3: tuple[AtivoCatalogoB3, ...] = (
    # --- Bancos Privados ---
    AtivoCatalogoB3(
        ticker="ITUB4",
        cnpj="60.872.504/0001-23",
        nome="Itaú Unibanco Holding",
        setor_besst=SetorBESST.BANCOS,
        subsegmento="BANCO_MULTIPLO",
        tipo_acao=TipoAcao.PN,
        tag_along=Decimal("0.800000"),
        eh_estatal=False,
    ),
    AtivoCatalogoB3(
        ticker="ITUB3",
        cnpj="60.872.504/0001-23",
        nome="Itaú Unibanco Holding",
        setor_besst=SetorBESST.BANCOS,
        subsegmento="BANCO_MULTIPLO",
        tipo_acao=TipoAcao.ON,
        tag_along=Decimal("1.000000"),
        eh_estatal=False,
    ),
    AtivoCatalogoB3(
        ticker="BBDC4",
        cnpj="60.746.948/0001-12",
        nome="Banco Bradesco",
        setor_besst=SetorBESST.BANCOS,
        subsegmento="BANCO_MULTIPLO",
        tipo_acao=TipoAcao.PN,
        tag_along=Decimal("0.800000"),
        eh_estatal=False,
    ),
    AtivoCatalogoB3(
        ticker="BBDC3",
        cnpj="60.746.948/0001-12",
        nome="Banco Bradesco",
        setor_besst=SetorBESST.BANCOS,
        subsegmento="BANCO_MULTIPLO",
        tipo_acao=TipoAcao.ON,
        tag_along=Decimal("1.000000"),
        eh_estatal=False,
    ),
    AtivoCatalogoB3(
        ticker="ITSA4",
        cnpj="61.532.644/0001-15",
        nome="Itaúsa",
        setor_besst=SetorBESST.BANCOS,
        subsegmento="HOLDING_FINANCEIRA",
        tipo_acao=TipoAcao.PN,
        tag_along=Decimal("0.800000"),
        eh_estatal=False,
    ),
    AtivoCatalogoB3(
        ticker="SANB11",
        cnpj="90.400.888/0001-42",
        nome="Banco Santander Brasil",
        setor_besst=SetorBESST.BANCOS,
        subsegmento="BANCO_MULTIPLO",
        tipo_acao=TipoAcao.UNIT,
        tag_along=Decimal("1.000000"),
        eh_estatal=False,
    ),
    AtivoCatalogoB3(
        ticker="ABCB4",
        cnpj="28.195.667/0001-06",
        nome="Banco ABC Brasil",
        setor_besst=SetorBESST.BANCOS,
        subsegmento="BANCO_CORPORATE",
        tipo_acao=TipoAcao.PN,
        tag_along=Decimal("1.000000"),
        eh_estatal=False,
    ),
    AtivoCatalogoB3(
        ticker="BPAC11",
        cnpj="30.306.294/0002-26",
        nome="BTG Pactual",
        setor_besst=SetorBESST.BANCOS,
        subsegmento="BANCO_INVESTIMENTO",
        tipo_acao=TipoAcao.UNIT,
        tag_along=Decimal("1.000000"),
        eh_estatal=False,
    ),
    # --- Energia Elétrica Privada ---
    AtivoCatalogoB3(
        ticker="TAEE11",
        cnpj="07.859.971/0001-30",
        nome="Taesa",
        setor_besst=SetorBESST.ENERGIA,
        subsegmento="TRANSMISSAO",
        tipo_acao=TipoAcao.UNIT,
        tag_along=Decimal("1.000000"),
        eh_estatal=False,
    ),
    AtivoCatalogoB3(
        ticker="ISAE4",
        cnpj="02.998.611/0001-04",
        nome="ISA Energia Brasil",
        setor_besst=SetorBESST.ENERGIA,
        subsegmento="TRANSMISSAO",
        tipo_acao=TipoAcao.PN,
        tag_along=Decimal("0.800000"),
        eh_estatal=False,
    ),
    AtivoCatalogoB3(
        ticker="ALUP11",
        cnpj="08.364.948/0001-38",
        nome="Alupar Investimento",
        setor_besst=SetorBESST.ENERGIA,
        subsegmento="TRANSMISSAO",
        tipo_acao=TipoAcao.UNIT,
        tag_along=Decimal("1.000000"),
        eh_estatal=False,
    ),
    AtivoCatalogoB3(
        ticker="EGIE3",
        cnpj="02.474.103/0001-19",
        nome="Engie Brasil Energia",
        setor_besst=SetorBESST.ENERGIA,
        subsegmento="GERACAO",
        tipo_acao=TipoAcao.ON,
        tag_along=Decimal("1.000000"),
        eh_estatal=False,
    ),
    AtivoCatalogoB3(
        ticker="CPFE3",
        cnpj="02.429.144/0001-93",
        nome="CPFL Energia",
        setor_besst=SetorBESST.ENERGIA,
        subsegmento="INTEGRADA",
        tipo_acao=TipoAcao.ON,
        tag_along=Decimal("1.000000"),
        eh_estatal=False,
    ),
    AtivoCatalogoB3(
        ticker="ENGI11",
        cnpj="00.864.214/0001-06",
        nome="Energisa",
        setor_besst=SetorBESST.ENERGIA,
        subsegmento="INTEGRADA",
        tipo_acao=TipoAcao.UNIT,
        tag_along=Decimal("1.000000"),
        eh_estatal=False,
    ),
    AtivoCatalogoB3(
        ticker="CPLE3",
        cnpj="76.483.817/0001-20",
        nome="Copel",
        setor_besst=SetorBESST.ENERGIA,
        subsegmento="INTEGRADA",
        tipo_acao=TipoAcao.ON,
        tag_along=Decimal("1.000000"),
        eh_estatal=False,
    ),
    AtivoCatalogoB3(
        ticker="EQTL3",
        cnpj="03.220.438/0001-73",
        nome="Equatorial Energia",
        setor_besst=SetorBESST.ENERGIA,
        subsegmento="INTEGRADA",
        tipo_acao=TipoAcao.ON,
        tag_along=Decimal("1.000000"),
        eh_estatal=False,
    ),
    # --- Saneamento Privado ---
    AtivoCatalogoB3(
        ticker="SBSP3",
        cnpj="43.776.517/0001-80",
        nome="Sabesp",
        setor_besst=SetorBESST.SANEAMENTO,
        subsegmento="AGUA_ESGOTO",
        tipo_acao=TipoAcao.ON,
        tag_along=Decimal("1.000000"),
        eh_estatal=False,
    ),
    AtivoCatalogoB3(
        ticker="ORVR3",
        cnpj="08.926.302/0001-05",
        nome="Orizon Valorização de Resíduos",
        setor_besst=SetorBESST.SANEAMENTO,
        subsegmento="RESIDUOS",
        tipo_acao=TipoAcao.ON,
        tag_along=Decimal("1.000000"),
        eh_estatal=False,
    ),
    # --- Seguros Privados ---
    AtivoCatalogoB3(
        ticker="PSSA3",
        cnpj="02.149.205/0001-69",
        nome="Porto Seguro",
        setor_besst=SetorBESST.SEGUROS,
        subsegmento="SEGUROS",
        tipo_acao=TipoAcao.ON,
        tag_along=Decimal("1.000000"),
        eh_estatal=False,
    ),
    AtivoCatalogoB3(
        ticker="IRBR3",
        cnpj="33.376.989/0001-91",
        nome="IRB(Re)",
        setor_besst=SetorBESST.SEGUROS,
        subsegmento="RESSEGUROS",
        tipo_acao=TipoAcao.ON,
        tag_along=Decimal("1.000000"),
        eh_estatal=False,
    ),
    # --- Telecomunicações Privadas ---
    AtivoCatalogoB3(
        ticker="VIVT3",
        cnpj="02.558.157/0001-62",
        nome="Telefônica Brasil",
        setor_besst=SetorBESST.TELECOM,
        subsegmento="TELECOM",
        tipo_acao=TipoAcao.ON,
        tag_along=Decimal("1.000000"),
        eh_estatal=False,
    ),
    AtivoCatalogoB3(
        ticker="TIMS3",
        cnpj="02.421.421/0001-11",
        nome="TIM Brasil",
        setor_besst=SetorBESST.TELECOM,
        subsegmento="TELECOM",
        tipo_acao=TipoAcao.ON,
        tag_along=Decimal("1.000000"),
        eh_estatal=False,
    ),
    # --- Estatais (excluídas automaticamente pela RN-34) ---
    AtivoCatalogoB3(
        ticker="BBAS3",
        cnpj="00.000.000/0001-91",
        nome="Banco do Brasil",
        setor_besst=SetorBESST.BANCOS,
        subsegmento="BANCO_MULTIPLO",
        tipo_acao=TipoAcao.ON,
        tag_along=Decimal("1.000000"),
        eh_estatal=True,
    ),
    AtivoCatalogoB3(
        ticker="BRSR6",
        cnpj="92.702.067/0001-96",
        nome="Banrisul",
        setor_besst=SetorBESST.BANCOS,
        subsegmento="BANCO_MULTIPLO",
        tipo_acao=TipoAcao.PN,
        tag_along=Decimal("0.800000"),
        eh_estatal=True,
    ),
    AtivoCatalogoB3(
        ticker="CMIG4",
        cnpj="17.155.730/0001-64",
        nome="Cemig",
        setor_besst=SetorBESST.ENERGIA,
        subsegmento="INTEGRADA",
        tipo_acao=TipoAcao.PN,
        tag_along=Decimal("0.800000"),
        eh_estatal=True,
    ),
    AtivoCatalogoB3(
        ticker="SAPR11",
        cnpj="76.484.013/0001-45",
        nome="Sanepar",
        setor_besst=SetorBESST.SANEAMENTO,
        subsegmento="AGUA_ESGOTO",
        tipo_acao=TipoAcao.UNIT,
        tag_along=Decimal("1.000000"),
        eh_estatal=True,
    ),
    AtivoCatalogoB3(
        ticker="CSMG3",
        cnpj="17.281.106/0001-03",
        nome="Copasa",
        setor_besst=SetorBESST.SANEAMENTO,
        subsegmento="AGUA_ESGOTO",
        tipo_acao=TipoAcao.ON,
        tag_along=Decimal("1.000000"),
        eh_estatal=True,
    ),
    AtivoCatalogoB3(
        ticker="BBSE3",
        cnpj="17.344.597/0001-94",
        nome="BB Seguridade",
        setor_besst=SetorBESST.SEGUROS,
        subsegmento="BANCASSURANCE",
        tipo_acao=TipoAcao.ON,
        tag_along=Decimal("1.000000"),
        eh_estatal=True,
    ),
    AtivoCatalogoB3(
        ticker="CXSE3",
        cnpj="34.020.354/0001-10",
        nome="Caixa Seguridade",
        setor_besst=SetorBESST.SEGUROS,
        subsegmento="BANCASSURANCE",
        tipo_acao=TipoAcao.ON,
        tag_along=Decimal("1.000000"),
        eh_estatal=True,
    ),
)


def sincronizar_universo_b3() -> int:
    """Faz upsert idempotente do catálogo BESST B3 na tabela ``ativo``."""
    exec_id = registrar_inicio_etl(job_nome="universo_b3", fonte="catalogo_b3")
    total = 0
    try:
        for item in CATALOGO_BESST_B3:
            upsert_ativo_catalogo(
                ticker=item.ticker,
                cnpj=item.cnpj,
                nome=item.nome,
                setor_besst=item.setor_besst,
                subsegmento=item.subsegmento,
                tipo_acao=item.tipo_acao,
                tag_along=item.tag_along,
                eh_estatal=item.eh_estatal,
            )
            total += 1
        finalizar_etl(exec_id, status="SUCESSO", registros_afetados=total)
        return total
    except Exception as exc:
        finalizar_etl(
            exec_id,
            status="ERRO",
            registros_afetados=total,
            erro_detalhe={"error": str(exc)},
        )
        raise
