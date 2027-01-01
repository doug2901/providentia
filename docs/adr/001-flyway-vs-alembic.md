# ADR-001: Adoção do Flyway para Migrations em vez do Alembic

- **Status:** Aceito
- **Data:** 2026-12-16

## Contexto
O Providentia exige integridade rígida no banco PostgreSQL (`NUMERIC(18,6)`, `CHECK` constraints, índices parciais e histórico financeiro auditável). Como o projeto não utiliza SQLAlchemy ORM, precisamos de uma ferramenta de versionamento de schema independente da camada de aplicação.

## Decisão
Adotar **Flyway** executando migrations em SQL puro (`db/migration/V1__*.sql`) como um container dedicado no Docker Compose (e *initContainer* / *Job* no Kubernetes).

## Alternativas Consideradas
- **Alembic:** Padrão no ecossistema Python, mas fortemente acoplado ao SQLAlchemy Metadata. O recurso de `autogenerate` costuma exigir ajustes manuais em `CHECK` constraints complexas e perde sentido sem ORM.

## Consequências
- **Positivas:** Controle total em SQL nativo do PostgreSQL; schema versionado e auditável; desacoplado da linguagem Python (reutilizável se o backend mudar); domínio técnico prévio do mantenedor.
- **Negativas:** Exige escrever DDL manualmente (mais explícito, porém um pouco mais verboso em evoluções frequentes).