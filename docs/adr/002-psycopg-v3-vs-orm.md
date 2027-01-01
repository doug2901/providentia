# ADR-002: Uso de psycopg v3 (SQL Puro) em vez de ORM

- **Status:** Aceito
- **Data:** 2026-12-16

## Contexto
A camada de dados do Providentia executa consultas analíticas e agregações de séries temporais (5 a 10 anos de proventos e balanços), além de upserts idempotentes no pipeline ETL.

## Decisão
Utilizar **`psycopg` (v3)** com SQL parametrizado isolado na camada `src/repository/`, mapeando resultados diretamente para `dataclasses` / modelos Pydantic tipados com `Decimal`.

## Alternativas Consideradas
- **SQLAlchemy 2.0 ORM:** Reduz boilerplate em CRUDs simples, mas adiciona uma camada de abstração que dificulta otimizar queries analíticas, controlar `NUMERIC`/`Decimal` com precisão explícita e depurar o SQL gerado.

## Consequências
- **Positivas:** SQL explícito, previsível e fácil de auditar; zero *N+1 queries* ocultas; curva de complexidade menor; conversão nativa e segura de `NUMERIC` do PostgreSQL para `Decimal` em Python.
- **Negativas:** Necessidade de manter as queries SQL manualmente sincronizadas com as migrations do Flyway (mitigado por testes de integração contra um container PostgreSQL real).