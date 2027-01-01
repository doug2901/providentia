"""Runner CLI/CronJob do pipeline ETL do Providentia."""

from __future__ import annotations

import argparse
import logging
import sys

from src.config import configure_logging
from src.etl.collectors.base import ResultadoColeta
from src.etl.collectors.cvm import coletar_cvm
from src.etl.collectors.mercado import coletar_mercado
from src.etl.collectors.setorial import coletar_setorial
from src.etl.collectors.tesouro import coletar_ntnb
from src.etl.seed_demo import executar_seed_demo
from src.etl.universe_b3 import sincronizar_universo_b3
from src.repository.connection import check_database_health, close_pool
from src.repository.etl_repo import limpar_dados_mercado_e_carteira

logger = logging.getLogger("providentia.etl")

JOBS_DISPONIVEIS = (
    "health",
    "seed_demo",
    "sync_real",
    "reset_e_sync_real",
    "ntnb",
    "mercado",
    "cvm",
    "setorial",
    "diario",
    "fundamentalista",
    "all",
)


def executar_job_etl(job: str) -> list[ResultadoColeta]:
    """Executa um job ETL isolado ou composto e retorna o resumo por coletor."""
    if job == "health":
        ok, err = check_database_health()
        if not ok:
            return [
                ResultadoColeta(
                    job_nome="health",
                    fonte="postgres",
                    status="ERRO",
                    registros_afetados=0,
                    erros=(str(err or "PostgreSQL indisponível"),),
                )
            ]
        return [
            ResultadoColeta(
                job_nome="health",
                fonte="postgres",
                status="SUCESSO",
                registros_afetados=1,
            )
        ]

    if job == "seed_demo":
        total = executar_seed_demo()
        return [
            ResultadoColeta(
                job_nome="seed_demo",
                fonte="seed_demo",
                status="SUCESSO",
                registros_afetados=total,
            )
        ]

    resultados: list[ResultadoColeta] = []

    if job == "reset_e_sync_real":
        logger.info("Limpando dados anteriores (preservando configuracao_global)...")
        limpar_dados_mercado_e_carteira()

    if job in {"sync_real", "reset_e_sync_real"}:
        total_cat = sincronizar_universo_b3()
        resultados.append(
            ResultadoColeta(
                job_nome="universo_b3",
                fonte="catalogo_b3",
                status="SUCESSO",
                registros_afetados=total_cat,
            )
        )
        resultados.append(coletar_ntnb())
        resultados.append(coletar_cvm())
        resultados.append(coletar_mercado())
        return resultados

    if job in {"ntnb", "diario", "all"}:
        resultados.append(coletar_ntnb())
    if job in {"mercado", "diario", "all"}:
        resultados.append(coletar_mercado())
    if job in {"cvm", "fundamentalista", "all"}:
        resultados.append(coletar_cvm())
    if job in {"setorial", "fundamentalista", "all"}:
        resultados.append(coletar_setorial())

    if not resultados:
        raise ValueError(f"Job ETL desconhecido: {job}")
    return resultados


def main(argv: list[str] | None = None) -> int:
    configure_logging()
    parser = argparse.ArgumentParser(description="Providentia ETL Runner")
    parser.add_argument(
        "--job",
        choices=list(JOBS_DISPONIVEIS),
        default="health",
        help="Job ETL a ser executado.",
    )
    args = parser.parse_args(argv)

    try:
        resultados = executar_job_etl(args.job)
        for res in resultados:
            logger.info(
                "ETL job=%s fonte=%s status=%s registros=%d erros=%d",
                res.job_nome,
                res.fonte,
                res.status,
                res.registros_afetados,
                len(res.erros),
            )
        if all(r.status == "ERRO" for r in resultados):
            return 1
        return 0
    finally:
        close_pool()


if __name__ == "__main__":
    sys.exit(main())
