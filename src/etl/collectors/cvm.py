"""Coletor de balanços DFP (Dados Abertos CVM — 10 anos, RN-02, RN-09, RN-13)."""

from __future__ import annotations

import csv
import io
import logging
import zipfile
from collections import defaultdict
from datetime import date
from decimal import Decimal

import httpx

from src.etl.collectors.base import (
    ResultadoColeta,
    StatusColeta,
    http_get_with_retry,
    normalizar_cnpj,
    parse_decimal_ptbr,
    quantize_6,
)
from src.repository.ativos_repo import AtivoRecord, listar_ativos, upsert_balanco_anual
from src.repository.etl_repo import finalizar_etl, registrar_inicio_etl

logger = logging.getLogger("providentia.etl.cvm")

CVM_DFP_ZIP_URL = "https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC/DFP/DADOS/dfp_cia_aberta_{ano}.zip"


def _eh_conta_lucro_liquido(cd_conta: str, ds_conta: str) -> bool:
    cd = cd_conta.strip()
    if cd == "3.11":
        return True
    if cd == "3.09":
        # Bancos (COSIF) reportam "Lucro/Prejuízo Consolidado do Período" na conta 3.09
        ds_up = ds_conta.strip().upper()
        return "LUCRO/PREJU" in ds_up and ("CONSOLIDADO" in ds_up or "PER" in ds_up)
    return False


def parse_cvm_dre_csv(
    csv_text: str,
    cnpjs_alvo: set[str],
) -> dict[tuple[str, int], Decimal]:
    """Extrai lucro líquido (CD_CONTA=3.11 padrão ou 3.09 Bancos/COSIF, ORDEM_EXERC=ÚLTIMO)."""
    reader = csv.DictReader(io.StringIO(csv_text), delimiter=";")
    resultados: dict[tuple[str, int], Decimal] = {}

    for row in reader:
        cnpj = normalizar_cnpj(row.get("CNPJ_CIA"))
        if cnpj not in cnpjs_alvo:
            continue
        if (row.get("ORDEM_EXERC") or "").strip().upper() != "ÚLTIMO":
            continue
        cd_conta = row.get("CD_CONTA") or ""
        ds_conta = row.get("DS_CONTA") or ""
        if not _eh_conta_lucro_liquido(cd_conta, ds_conta):
            continue

        dt_fim = (row.get("DT_FIM_EXERC") or "").strip()
        if len(dt_fim) < 4 or not dt_fim[:4].isdigit():
            continue
        ano_fiscal = int(dt_fim[:4])

        valor = parse_decimal_ptbr(row.get("VL_CONTA"))
        if valor is None:
            continue

        escala = (row.get("ESCALA_MOEDA") or "UNIDADE").strip().upper()
        fator = Decimal("1000") if escala == "MIL" else Decimal("1")
        chave = (cnpj, ano_fiscal)
        # Prioriza 3.11 caso ambos apareçam no mesmo CSV
        if cd_conta.strip() == "3.11" or chave not in resultados:
            resultados[chave] = quantize_6(valor * fator)

    return resultados


def _ler_csv_zip(zf: zipfile.ZipFile, nome: str) -> str:
    with zf.open(nome) as raw_file:
        content = raw_file.read()
    try:
        return content.decode("latin-1")
    except UnicodeDecodeError:
        return content.decode("utf-8-sig", errors="replace")


def parse_cvm_zip_balancos(
    zip_bytes: bytes,
    cnpjs_alvo: set[str],
) -> dict[tuple[str, int], Decimal]:
    """Abre o ZIP DFP da CVM em memória, lê ``DRE_con`` e complementa com ``DRE_ind``."""
    resultados: dict[tuple[str, int], Decimal] = {}
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        nomes_con = [
            nome for nome in zf.namelist() if "DRE_con" in nome and nome.lower().endswith(".csv")
        ]
        if nomes_con:
            resultados.update(parse_cvm_dre_csv(_ler_csv_zip(zf, nomes_con[0]), cnpjs_alvo))

        cnpjs_encontrados = {cnpj for cnpj, _ in resultados}
        faltantes = cnpjs_alvo - cnpjs_encontrados
        if faltantes:
            nomes_ind = [
                nome
                for nome in zf.namelist()
                if "DRE_ind" in nome and nome.lower().endswith(".csv")
            ]
            if nomes_ind:
                resultados.update(parse_cvm_dre_csv(_ler_csv_zip(zf, nomes_ind[0]), faltantes))
    return resultados


def coletar_cvm(
    *,
    anos: list[int] | None = None,
    client: httpx.Client | None = None,
) -> ResultadoColeta:
    """Coleta DFP (últimos 10 anos fechados por padrão) para todos os tickers com CNPJ."""
    exec_id = registrar_inicio_etl(job_nome="cvm", fonte="cvm_dfp")
    ano_atual = date.today().year
    anos_alvo = anos if anos is not None else list(range(ano_atual - 10, ano_atual))

    ativos = listar_ativos(apenas_monitorados=True)
    ativos_por_cnpj: dict[str, list[AtivoRecord]] = defaultdict(list)
    for ativo in ativos:
        cnpj = normalizar_cnpj(ativo.cnpj)
        if cnpj:
            ativos_por_cnpj[cnpj].append(ativo)

    if not ativos_por_cnpj:
        finalizar_etl(exec_id, status="SUCESSO", registros_afetados=0)
        return ResultadoColeta(
            job_nome="cvm",
            fonte="cvm_dfp",
            status="SUCESSO",
            registros_afetados=0,
        )

    cnpjs_alvo = set(ativos_por_cnpj.keys())
    registros = 0
    erros: list[str] = []
    anos_ok = 0

    for ano in anos_alvo:
        try:
            url = CVM_DFP_ZIP_URL.format(ano=ano)
            resp = http_get_with_retry(url, client=client, retries=2, timeout=90.0)
            balancos = parse_cvm_zip_balancos(resp.content, cnpjs_alvo)
            for (cnpj, ano_fiscal), lucro_liq in balancos.items():
                for ativo in ativos_por_cnpj[cnpj]:
                    upsert_balanco_anual(
                        ativo_id=ativo.id,
                        ano_fiscal=ano_fiscal,
                        lucro_liquido_recorrente=lucro_liq,
                        lpa_recorrente=None,
                        proventos_brutos_totais=None,
                        acoes_totais=None,
                        fonte="cvm",
                    )
                    registros += 1
            anos_ok += 1
        except Exception as exc:  # noqa: BLE001
            logger.warning("Falha ao processar DFP CVM %d: %s", ano, exc)
            erros.append(f"DFP {ano}: {exc}")

    status: StatusColeta
    if erros and anos_ok > 0:
        status = "PARCIAL"
    elif erros:
        status = "ERRO"
    else:
        status = "SUCESSO"

    finalizar_etl(
        exec_id,
        status=status,
        registros_afetados=registros,
        erro_detalhe={"erros": erros} if erros else None,
    )
    return ResultadoColeta(
        job_nome="cvm",
        fonte="cvm_dfp",
        status=status,
        registros_afetados=registros,
        erros=tuple(erros),
    )
