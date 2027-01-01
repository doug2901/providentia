# SDD — Arquitetura Técnica do Providentia

| Campo | Valor |
| :--- | :--- |
| **Projeto** | Providentia (Análise Previdenciária — Metodologia Barsi) |
| **Status** | Aprovado (v1.1 — Especificação Completa para Implementação) |
| **Autor** | Douglas Noronha |
| **Referência de Domínio** | [docs/01-regras-negocio.md](01-regras-negocio.md) (`RN-01` a `RN-35`) |
| **ADRs Relacionadas** | [ADR-001](adr/001-flyway-vs-alembic.md) (Flyway), [ADR-002](adr/002-psycopg-v3-vs-orm.md) (`psycopg` v3), [ADR-003](adr/003-docker-compose-k8s-fastapi-streamlit.md) (Docker Compose + K8s / FastAPI + Streamlit) |

---

## 1. Objetivos e Não-Objetivos

**Objetivos**
- Automatizar a análise fundamentalista e o cálculo de Preço-Teto dinâmico (ancorado na NTN-B) para ações dos setores BESST.
- Garantir precisão financeira absoluta (`Decimal` em Python / `NUMERIC(18,6)` no PostgreSQL), sem aritmética de ponto flutuante.
- Isolar regras de qualidade da empresa, valuation e alocação mensal para impedir contaminação entre critérios.
- Operar localmente com baixo custo operacional (`docker compose up`), mantendo aderência **12-Factor App** para portabilidade direta ao Kubernetes.

**Não-Objetivos (v1)**
- Multiusuário, autenticação OAuth2 ou controle de acesso (RBAC).
- Execução automática de ordens na B3 (o sistema gera recomendação; a execução é manual).
- Streaming em tempo real / Kafka (o domínio opera em cadência diária/trimestral).

---

## 2. Visão de Arquitetura

O sistema segue uma arquitetura em camadas com **funil sequencial de 3 estágios** no núcleo de domínio:

```mermaid
flowchart LR
    UI["Streamlit UI<br/>(Dashboard v1)"] -->|HTTP / REST| API["FastAPI<br/>(OpenAPI / Probes)"]
    
    subgraph Engine ["Motor de Decisão (Funil 3 Estágios)"]
        direction TB
        E1["1. Qualidade & Risco<br/>(qualidade.py — Strategy BESST)"]
        E2["2. Valuation<br/>(valuation.py — Preço-Teto / IQR)"]
        E3["3. Alocação Mensal<br/>(alocador.py — Gap + Calendário)"]
        E1 --> E2 --> E3
    end

    API --> Engine
    Engine --> Repo["Repository<br/>(psycopg v3 — SQL puro)"]
    Repo --> DB[("PostgreSQL 16<br/>(NUMERIC 18,6)")]

    ETL["ETL Job / CronJob<br/>(CVM · B3 · NTN-B · Fontes Setoriais)"] --> Repo
    Flyway["Flyway Migrate<br/>(db/migration/V*.sql)"] -.->|Schema Versionado| DB
```

**Princípios arquiteturais obrigatórios:**
1. **Domínio Puro:** `src/domain/` não importa `psycopg`, `fastapi`, `streamlit` nem faz chamadas de rede. Opera apenas sobre entidades tipadas (`Decimal`, `date`, `Enum`).
2. **UI desacoplada:** Streamlit (`src/ui/`) consome exclusivamente a API FastAPI via HTTP (`httpx`), nunca o PostgreSQL diretamente (`ADR-003`).
3. **Fail-Safe financeiro:** ausência de dado crítico ou falha de scraper nunca promove silenciosamente um ativo a `APROVADO_APORTE`.

---

## 3. Estrutura de Diretórios

```text
Providentia/
├── docs/
│   ├── 01-regras-negocio.md
│   ├── 02-sdd-arquitetura.md
│   └── adr/
├── db/
│   └── migration/
│       ├── V1__initial_schema.sql
│       ├── V2__seed_configuracoes.sql
│       ├── V3__estatais_e_multi_ticker_cnpj.sql
│       └── V4__calibrar_yield_alvo.sql
├── src/
│   ├── config.py                  # Settings 12-Factor (pydantic-settings)
│   ├── domain/
│   │   ├── models.py              # Dataclasses/Enums imutáveis (Decimal)
│   │   ├── qualidade.py           # Estágio 1: Camada 1 + Strategy BESST + Estados
│   │   ├── valuation.py           # Estágio 2: JCP líquido, IQR, DPA, Preço-Teto
│   │   └── alocador.py            # Estágio 3: Calendário 12m, Score S_i, Tetos 20/35%
│   ├── repository/
│   │   ├── connection.py          # Pool psycopg v3 + registro de tipos
│   │   ├── ativos_repo.py         # Ativos, cotações, balanços, indicadores, auditorias
│   │   ├── proventos_repo.py      # Proventos e séries históricas
│   │   ├── carteira_repo.py       # Livro de lançamentos e visão derivada da posição
│   │   ├── config_repo.py         # Parâmetros globais e macro NTN-B
│   │   └── etl_repo.py            # Log de execuções ETL e upserts idempotentes
│   ├── services/
│   │   └── motor_service.py       # Orquestração entre repositórios e motor de domínio
│   ├── etl/
│   │   ├── runner.py              # Orquestrador CLI/CronJob com isolamento de falhas
│   │   ├── universe_b3.py         # Catálogo automático BESST B3 (privadas + flag estatal)
│   │   ├── seed_demo.py           # Carga inicial opcional (apenas testes/demo)
│   │   └── collectors/
│   │       ├── base.py            # Protocolo de coletor + retry/circuit breakers
│   │       ├── cvm.py             # DFP/ITR (Dados Abertos CVM)
│   │       ├── tesouro.py         # Taxa real NTN-B longa (Tesouro Direto)
│   │       ├── mercado.py         # brapi.dev (primário) + yfinance (fallback)
│   │       └── setorial.py        # BCB IF.data, SUSEP SES e scraper StatusInvest
│   ├── api/
│   │   ├── main.py                # App FastAPI, OpenAPI, probes (/healthz, /readyz)
│   │   ├── schemas.py             # DTOs Pydantic v2 (Decimal serializado como string)
│   │   └── routers/               # ativos, proventos, carteira, alocacao, config_etl
│   └── ui/
│       ├── app.py                 # Entrypoint Streamlit
│       ├── api_client.py          # Cliente HTTP (httpx) para a FastAPI
│       ├── formatting.py          # Formatadores financeiros (Decimal) e badges
│       └── views/                 # Radar, Aporte, Calendário, Carteira, Auditoria
├── tests/
│   ├── unit/                      # RN-01..RN-33, UI client e manifestos K8s
│   ├── integration/               # Repository contra PostgreSQL 16 + Flyway real
│   ├── api/                       # Contratos FastAPI (TestClient)
│   └── etl/                       # Parsers com fixtures locais (offline)
├── deploy/
│   ├── docker/                    # Dockerfile multi-target (api, ui, etl, dev)
│   └── k8s/                       # Manifestos + kustomization.yaml (validados via KinD)
├── docker-compose.yml
├── pyproject.toml
├── README.md
└── .env.example
```

---

## 4. Modelo de Dados (PostgreSQL 16 + Flyway)

Todas as colunas monetárias e de quantidade usam `NUMERIC(18,6)`; taxas, percentuais e múltiplos usam `NUMERIC(10,6)`. As migrations vivem em `db/migration/` (`ADR-001`) e são validadas por testes de integração contra PostgreSQL real (`ADR-002`).

```mermaid
erDiagram
    configuracao_global {
        varchar chave PK
        numeric valor_numerico
        text valor_texto
        timestamptz atualizado_em
    }

    macro_ntnb_diaria {
        date data_referencia PK
        varchar titulo
        numeric taxa_real_anual
        varchar fonte
    }

    ativo ||--o{ mercado_cotacao_diaria : possui
    ativo ||--o{ provento : paga
    ativo ||--o{ balanco_anual : publica
    ativo ||--o{ indicador_trimestral : reporta
    ativo ||--o{ auditoria_manual : revisado_em
    ativo ||--o{ carteira_lancamento : movimenta
    ativo ||--o{ snapshot_avaliacao : gera

    ativo {
        bigint id PK
        varchar ticker UK
        varchar cnpj
        varchar setor_besst
        varchar subsegmento
        varchar tipo_acao
        numeric tag_along
        numeric peso_alvo
        boolean tese_ativa
        date data_ultima_auditoria_manual
    }

    mercado_cotacao_diaria {
        bigint id PK
        bigint ativo_id FK
        date data_pregao
        numeric preco_fechamento
        numeric adtv_21d
    }

    provento {
        bigint id PK
        bigint ativo_id FK
        varchar tipo
        date data_com
        date data_pagamento
        numeric valor_bruto_ajustado
        boolean eh_extraordinario
    }

    balanco_anual {
        bigint id PK
        bigint ativo_id FK
        int ano_fiscal
        numeric lucro_liquido_recorrente
        numeric lpa_recorrente
        numeric proventos_brutos_totais
    }

    indicador_trimestral {
        bigint id PK
        bigint ativo_id FK
        int ano
        smallint trimestre
        numeric lpa_12m
        numeric roe
        numeric divida_liquida_ebitda
        jsonb fonte_map
    }

    auditoria_manual {
        bigint id PK
        bigint ativo_id FK
        date data_auditoria
        boolean tese_ativa
        jsonb flags_quarentena
        jsonb override_metricas
    }

    carteira_lancamento {
        bigint id PK
        bigint ativo_id FK
        date data_evento
        varchar tipo_evento
        numeric quantidade
        numeric preco_unitario
        numeric valor_total
    }

    snapshot_avaliacao {
        bigint id PK
        bigint ativo_id FK
        timestamptz executado_em
        varchar estado
        numeric dpa_proj
        numeric preco_teto
        numeric margem_seguranca
    }
```

### 4.1. Especificação das Tabelas e Restrições Críticas

1. **`configuracao_global`** (`RN-06`, `RN-14`, `RN-26`, `RN-27`, `RN-33`)
   - Colunas: `chave VARCHAR(64) PRIMARY KEY`, `valor_numerico NUMERIC(18,6)`, `valor_texto TEXT`, `descricao TEXT NOT NULL`, `atualizado_em TIMESTAMPTZ NOT NULL DEFAULT now()`.
   - *Seed inicial (`V2__seed_configuracoes.sql`):*
     - `aliquota_ir_jcp = 0.175000` (parametrizável conforme legislação vigente — `RN-06`)
     - `yield_piso_barsi = 0.060000` (`RN-14`)
     - `spread_risco_equity = 0.010000` (calibrado via `V4__calibrar_yield_alvo.sql` — `RN-14`)
     - `yield_alvo_maximo = 0.080000` (teto máximo do Yield Alvo — `V4__calibrar_yield_alvo.sql`, `RN-14`)
     - `adtv_minimo = 5000000.000000` (`RN-04`)
     - `tag_along_minimo = 0.800000` (`RN-05`)
     - `dias_max_auditoria = 100` (`RN-26`)
     - `peso_max_ativo = 0.200000` (`RN-27`)
     - `peso_max_setor = 0.350000` (`RN-27`)
     - `max_ativos_aporte_mes = 2` (`RN-33`)
     - `piso_mensal_dividendos = 0.000000` (piso em R\$ por mês para `Cobertura_i`; `0` significa exigir ao menos 1 pagador habitual por mês)

2. **`ativo`** (`RN-01`, `RN-05`, `RN-26`, `RN-27`)
   - `setor_besst`: `CHECK (setor_besst IN ('BANCOS', 'ENERGIA', 'SANEAMENTO', 'SEGUROS', 'TELECOM'))`.
   - `subsegmento`: usado para diferenciação setorial (ex.: em `ENERGIA`: `'TRANSMISSAO'`, `'GERACAO'`, `'DISTRIBUICAO'`, `'INTEGRADA'` — `RN-18`).
   - `tipo_acao`: `CHECK (tipo_acao IN ('ON', 'PN', 'UNIT'))`.
   - `tag_along`: `CHECK (tag_along >= 0 AND tag_along <= 1)`.
   - `peso_alvo`: `CHECK (peso_alvo >= 0 AND peso_alvo <= 0.200000)`.
   - `ativo_monitorado BOOLEAN NOT NULL DEFAULT TRUE`, `tese_ativa BOOLEAN NOT NULL DEFAULT TRUE`, `data_ultima_auditoria_manual DATE`.
   - Índice parcial: `CREATE INDEX idx_ativo_monitorado ON ativo (setor_besst, ticker) WHERE ativo_monitorado = TRUE;`.

3. **`mercado_cotacao_diaria`** (`RN-04`, `RN-15`)
   - `UNIQUE (ativo_id, data_pregao)`, `CHECK (preco_fechamento > 0)`, `CHECK (adtv_21d >= 0)`.
   - Índice composto `(ativo_id, data_pregao DESC)` para leitura rápida da cotação mais recente.

4. **`macro_ntnb_diaria`** (`RN-14`)
   - `data_referencia DATE PRIMARY KEY`, `titulo VARCHAR(64) NOT NULL`, `taxa_real_anual NUMERIC(10,6) NOT NULL CHECK (taxa_real_anual >= 0)`, `fonte VARCHAR(32) NOT NULL`, `coletado_em TIMESTAMPTZ NOT NULL DEFAULT now()`.

5. **`provento`** (`RN-03`, `RN-06`..`RN-12`, `RN-30`, `RN-31`)
   - `tipo`: `CHECK (tipo IN ('DIVIDENDO', 'JCP'))`.
   - `valor_bruto_ajustado NUMERIC(18,6) NOT NULL CHECK (valor_bruto_ajustado > 0)` (já ajustado por desdobramentos/grupamentos/bonificações — `RN-07`), mais `valor_bruto_original NUMERIC(18,6)` e `fator_ajuste NUMERIC(18,6) DEFAULT 1`.
   - `eh_extraordinario BOOLEAN NOT NULL DEFAULT FALSE`, `motivo_extraordinario TEXT`, `editado_manualmente BOOLEAN NOT NULL DEFAULT FALSE`.
   - Chave de idempotência: `UNIQUE (ativo_id, tipo, data_com, data_pagamento)`.
   - Regra de upsert ETL: se `editado_manualmente = TRUE`, o ETL **não** sobrescreve `eh_extraordinario` nem `motivo_extraordinario`.
   - Índice parcial: `CREATE INDEX idx_provento_recorrente_pag ON provento (ativo_id, data_pagamento) WHERE eh_extraordinario = FALSE;`.

6. **`balanco_anual`** (`RN-02`, `RN-09`)
   - `UNIQUE (ativo_id, ano_fiscal)`.
   - Colunas: `lucro_liquido_recorrente NUMERIC(18,6)`, `lpa_recorrente NUMERIC(18,6)`, `proventos_brutos_totais NUMERIC(18,6)`, `acoes_totais NUMERIC(18,6)`, `fonte VARCHAR(32)`, `coletado_em TIMESTAMPTZ`.

7. **`indicador_trimestral`** (`RN-13`, `RN-16`..`RN-25`)
   - `UNIQUE (ativo_id, ano, trimestre)` com `CHECK (trimestre BETWEEN 1 AND 4)`.
   - Métricas comuns: `lpa_12m`, `roe`, `p_vp`, `p_vp_media_5a`, `divida_liquida_ebitda`, `margem_ebitda`, `capex_receita`, `fcl_12m`, `proventos_pagos_12m`.
   - Métricas específicas BESST (nullable conforme setor):
     - Bancos: `indice_basileia`, `inadimplencia_90d`, `pdd_sobre_carteira`, `pdd_tendencia` (`'ESTAVEL'`, `'DECRESCENTE'`, `'CRESCENTE'`).
     - Energia: `prazo_medio_concessao_anos`, `dividendo_financiado_divida BOOLEAN`.
     - Saneamento: `indice_perdas_distribuicao`, `reajuste_tarifario_regular BOOLEAN`, `aderente_universalizacao BOOLEAN`.
     - Seguros: `indice_combinado`, `sinistralidade`, `crescimento_real_premios`.
     - Telecom: `arpu`, `churn`.
   - Rastreabilidade: `fonte_map JSONB NOT NULL DEFAULT '{}'::jsonb` registra a origem de cada campo (`cvm`, `bcb_ifdata`, `susep`, `statusinvest`, `manual`).

8. **`auditoria_manual`** (`RN-26` + gatilhos qualitativos)
   - Registra cada revisão trimestral feita pelo usuário (mantendo histórico auditável) e atualiza `ativo.data_ultima_auditoria_manual` e `ativo.tese_ativa` na mesma transação.
   - `flags_quarentena JSONB NOT NULL DEFAULT '{}'::jsonb` com chaves tipadas validadas pela API:
     - `salto_abrupto_inadimplencia` (`RN-17`)
     - `concessao_sem_plano_renovacao` (`RN-19`)
     - `dividendo_via_aumento_divida` (`RN-19`)
     - `intervencao_politica_tarifa` (`RN-21`)
     - `risco_caducidade_contrato` (`RN-21`)
     - `perda_canal_exclusivo` (`RN-23`)
     - `fato_relevante_destrutivo` (`RN-26`)
   - `override_metricas JSONB NOT NULL DEFAULT '{}'::jsonb`: permite sobrescrever manualmente qualquer indicador setorial caso um scraper esteja indisponível ou divergente do release oficial (com precedência sobre o valor coletado no mesmo trimestre).

9. **`carteira_lancamento`** (Livro de Lançamentos — Posição + Caixa Selic + Dividendos)
   - `tipo_evento`: `CHECK (tipo_evento IN ('COMPRA', 'VENDA', 'BONIFICACAO', 'DESDOBRAMENTO', 'GRUPAMENTO', 'PROVENTO_CREDITADO', 'APORTE_CAIXA', 'RESGATE_CAIXA', 'RENDIMENTO_SELIC'))`.
   - `CHECK`: eventos de ações (`COMPRA`, `VENDA`, `BONIFICACAO`, `DESDOBRAMENTO`, `GRUPAMENTO`, `PROVENTO_CREDITADO`) exigem `ativo_id IS NOT NULL`; eventos exclusivos de caixa (`APORTE_CAIXA`, `RESGATE_CAIXA`, `RENDIMENTO_SELIC`) exigem `ativo_id IS NULL`.
   - **Derivação da Posição Atual (via SQL/Repository):**
     - `quantidade_atual(ativo)`: soma líquida de `COMPRA` + `BONIFICACAO` − `VENDA`, ajustada cronologicamente por `DESDOBRAMENTO` (`* fator_evento`) e `GRUPAMENTO` (`/ fator_evento`).
     - `saldo_caixa_selic`: soma de `APORTE_CAIXA` + `RENDIMENTO_SELIC` + `PROVENTO_CREDITADO` + `VENDA` − `COMPRA` − `RESGATE_CAIXA`.
     - `dividendos_mes_anterior`: soma de `valor_total` onde `tipo_evento = 'PROVENTO_CREDITADO'` no mês calendário imediatamente anterior à data de referência (`RN-33` / Seção 6.2).

10. **`etl_execucao`** e **`snapshot_avaliacao`**
    - `etl_execucao`: `id`, `job_nome`, `fonte`, `iniciado_em`, `finalizado_em`, `status` (`'SUCESSO'`, `'PARCIAL'`, `'ERRO'`), `registros_afetados`, `erro_detalhe JSONB`.
    - `snapshot_avaliacao`: histórico das saídas do motor (estado, `dpa_proj`, `yield_alvo`, `preco_teto`, `margem_seguranca`, `motivos JSONB`) para auditoria temporal.

---

## 5. Detalhamento do Motor de Decisão (Funil de 3 Estágios)

**Convenção numérica:** todo cálculo usa `decimal.Decimal` com precisão interna de 28 dígitos e arredondamento final `ROUND_HALF_UP` (6 casas para valores unitários/taxas; 2 casas apenas na apresentação monetária). `float` é proibido em `src/domain/`.

### 5.1. Estágio 1 — Qualidade, Risco e Máquina de Estados (`qualidade.py`)

Implementa um `Protocol` `AvaliadorSetorial` com 5 estratégias (`BancosStrategy`, `EnergiaStrategy`, `SaneamentoStrategy`, `SegurosStrategy`, `TelecomStrategy`).

**Regras de validação e precedência de estados:**
1. **Camada 1 — Elegibilidade Universal (`RN-01`..`RN-05`):**
   - Setor BESST válido (`RN-01`).
   - Lucro líquido recorrente $> 0$ em $\ge 8$ dos últimos 10 anos fiscais fechados (`RN-02`).
   - Soma anual de proventos $> 0$ em todos os últimos 5 anos fiscais fechados (`RN-03`).
   - `adtv_21d >= adtv_minimo` (R\$ 5.000.000,00 — `RN-04`).
   - `tag_along >= tag_along_minimo` (80% — `RN-05`).
   - *Efeito:* ativo fora da Camada 1 não pode ser `APROVADO_APORTE`; se já houver posição em carteira, entra em `QUARENTENA_REVISAO` com motivo explícito.
2. **Camada 2 — Gatilhos Vermelhos Setoriais (`RN-17`, `RN-19`, `RN-21`, `RN-23`, `RN-25`):**
   - Avalia os 2 últimos trimestres (ex.: `ROE < 10%` por 2 trimestres consecutivos em Bancos — `RN-17`) e as `flags_quarentena` da auditoria mais recente.
   - **Regra de dado ausente (Fail-Safe):** se um indicador obrigatório do setor estiver `NULL` (ex.: falha de scraper sem override manual), o motor **não** assume sinal verde; registra `DADO_AUSENTE` e bloqueia aportes (`BLOQUEADO_REVISAO`) até saneamento.
   - *Precedência:* qualquer violação de Gatilho Vermelho ou `tese_ativa == False` impõe **`QUARENTENA_REVISAO`** imediatamente (precedência máxima).
3. **Camada 3 — Trava de Revisão Trimestral (`RN-26`):**
   - Se não está em quarentena e (`data_ultima_auditoria_manual IS NULL` ou `(data_ref - data_ultima_auditoria_manual).days > dias_max_auditoria`), o estado é **`BLOQUEADO_REVISAO`**.
4. **Resolução com Estágio 2 (Preço-Teto):**
   - Somente ativos que passaram nas etapas 1, 2 e 3 seguem para classificação de preço:
     - $P_{atual} \le P_{teto} \implies$ **`APROVADO_APORTE`**
     - $P_{atual} > P_{teto} \implies$ **`AGUARDAR_PRECO`**

### 5.2. Estágio 2 — Valuation e Preço-Teto Dinâmico (`valuation.py`)

Pipeline determinístico para um ativo na data de referência `data_ref`:
1. **Janela fechada (`RN-11`):** define os 5 anos fiscais completos $A = [t_{ref} - 5, \dots, t_{ref} - 1]$ (onde $t_{ref}$ é o ano de `data_ref`).
2. **Filtro de extraordinários (`RN-08`):** descarta registros de `provento` com `eh_extraordinario = TRUE`.
3. **Normalização líquida (`RN-06`, `RN-07`):** a partir de $D_{bruto, i}$ (`valor_bruto_ajustado`):
   - Dividendo: $D_{liq, i} = D_{bruto, i}$
   - JCP: $D_{liq, i} = D_{bruto, i} \cdot (1 - \tau_{ir})$
4. **Teto de payout anual (`RN-09`):** para cada ano $t \in A$, se `proventos_brutos_recorrentes_t > 1.10 * lpa_recorrente_t` (ou equivalente total sobre lucro líquido recorrente):
   - Se $LPA_t \le 0$, o provento ajustado do ano $t$ é zerado (`0`).
   - Caso contrário, aplica-se fator proporcional $\alpha_t = \frac{1.10 \cdot LPA_t}{D_{bruto, t}}$ sobre $D_{liq, t}$.
5. **Filtro IQR (`RN-10`):** sobre o vetor ordenado de 5 valores anuais $[d_1 \le d_2 \le d_3 \le d_4 \le d_5]$, calcula $Q_1$ e $Q_3$ por interpolação linear determinística (equivalente ao método inclusivo padrão de percentis 25% e 75%: para $n=5$, $Q_1 = d_2$ e $Q_3 = d_4$), define $L_{sup} = Q_3 + 1.5 \cdot (Q_3 - Q_1)$ e aplica $D_{ajustado, t} = \min(D_{liq, t}, L_{sup})$.
6. **Média ponderada (`RN-12`):** pesos $w = [1, 2, 3, 4, 5]$ do ano mais antigo ao mais recente ($\sum w = 15$).
7. **Trava de sustentabilidade (`RN-13`):** $DPA_{proj} = \max\left(0, \min(DPA_{base}, 1.10 \cdot LPA_{12m})\right)$.
8. **Yield Alvo e Preço-Teto (`RN-14`, `RN-15`):**
   - $Y_{alvo} = \min\left(\max(Y_{piso}, r_{NTNB} + S_{risco}), Y_{max}\right)$ (`yield_piso_barsi`, `spread_risco_equity`, `yield_alvo_maximo`)
   - $P_{teto} = \frac{DPA_{proj}}{Y_{alvo}}$ e $\text{MS} = \frac{P_{teto} - P_{atual}}{P_{teto}}$ (se $P_{teto} = 0$, $\text{MS} = -1$).

### 5.3. Estágio 3 — Calendário 12 Meses e Alocador Mensal (`alocador.py`)

1. **Regra do Caixa de Oportunidade (`RN-28`):** se nenhum ativo estiver em `APROVADO_APORTE`, retorna recomendação integral para `TESOURO_SELIC` no valor de $V_{aporte}$.
2. **Calendário Habitual (`RN-30`, `RN-31`):** considerando os últimos 3 anos fiscais completos, um mês $m \in \lbrace 1..12 \rbrace$ é habitual para o ativo $i$ se houver crédito (`data_pagamento`) naquele mês em pelo menos 2 desses 3 anos.
3. **Cálculo de `Cobertura_i`:**
   - Identifica o conjunto $M_{desc}$ de meses descobertos na carteira atual: meses em que a projeção mensal de dividendos da carteira atual é menor que `piso_mensal_dividendos` (ou meses sem nenhum ativo pagador habitual quando `piso_mensal_dividendos == 0`).
   - Se $\lvert M_{desc} \rvert = 0$, então $\text{Cobertura}_i = 0$; caso contrário, $\text{Cobertura}_i = \frac{\lvert M_{hab, i} \cap M_{desc} \rvert}{\lvert M_{desc} \rvert}$.
4. **Score $S_i$ e Limites de Concentração (`RN-27`, `RN-33`):**
   - Calcula $\text{PesoAtualPosAporte}_i = \frac{\text{ValorPosicao}_i}{\text{PatrimonioAcoes} + V_{aporte}}$, $\text{MS}_{norm, i}$, $\text{Gap}_{norm, i}$ e o Score $S_i$ conforme Seção 6.2 de [01-regras-negocio.md](01-regras-negocio.md).
   - Seleciona os top `max_ativos_aporte_mes` (padrão `2`) ativos com maior $S_i$ que possuam folga abaixo dos tetos `peso_max_ativo` (20%) e `peso_max_setor` (35%).
   - Distribui $V_{aporte}$ proporcionalmente a $S_i$, aplicando o teto máximo permitido em reais por ativo (`cap_ativo`) e por setor (`cap_setor`), e arredondando para baixo em número inteiro de ações (`floor(valor_alocado / preco_atual)`).
   - Qualquer saldo residual (troco de lote unitário ou excedente bloqueado pelos tetos de 20%/35%) é direcionado ao `TESOURO_SELIC` (Caixa de Oportunidade).

---

## 6. Pipeline ETL e Estratégia de Fontes de Dados

O ETL segue uma arquitetura de **coletores independentes com fallback e rastreabilidade por campo (`fonte_map`)**, executada como job stateless via CLI (`python -m src.etl.runner`) no Docker Compose ou `CronJob` no Kubernetes.

### 6.1. Matriz de Fontes e Fallback

| Domínio de Dados | Fonte Primária | Fonte Secundária / Fallback | Cadência | Regras Alimentadas |
| :--- | :--- | :--- | :--- | :--- |
| **Cotações, ADTV 21d e Eventos Corporativos** | `brapi.dev` (plano gratuito/token opcional) | `yfinance` | Diária (19h BRT, dias úteis) | `RN-04`, `RN-07`, `RN-15` |
| **Proventos (JCP vs Dividendo, Data-Com, Data-Pag)** | `brapi.dev` + scraper StatusInvest (para classificação JCP/Dividendo e data de pagamento) | `yfinance` (com alerta de revisão de tipo JCP/Div) | Diária (19h BRT, dias úteis) | `RN-03`, `RN-06`..`RN-12`, `RN-30`, `RN-31` |
| **Taxa Real NTN-B Longa** | Dados Abertos Tesouro Direto (CSV/JSON oficial — IPCA+ referência ~10-15 anos) | Última taxa válida + alerta após 5 dias úteis | Diária (19h BRT, dias úteis) | `RN-14` |
| **Balanços DFP (10 anos) e ITR (Trimestral)** | Dados Abertos CVM (CSV ZIP oficiais por CNPJ) | Scraper StatusInvest | Semanal / Pós-temporada de balanços | `RN-02`, `RN-09`, `RN-13`, ROE, Dív.Líq/EBITDA, FCL, CAPEX |
| **Bancos (Basileia, Inadimplência, PDD)** | API / Dados Abertos BCB (`IF.data`) | Scraper RI / Override `RN-26` | Trimestral | `RN-16`, `RN-17` |
| **Seguros (Índice Combinado, Sinistralidade, Prêmios)** | Dados Abertos SUSEP (`SES`) | Scraper RI / Override `RN-26` | Trimestral | `RN-22`, `RN-23` |
| **Tag Along, Concessões, Perdas Saneamento, ARPU/Churn** | Scrapers estruturados (StatusInvest / páginas de RI) | Override manual na Revisão Trimestral (`RN-26`) | Semanal / Trimestral | `RN-05`, `RN-18`..`RN-21`, `RN-24`, `RN-25` |

### 6.2. Garantias Operacionais do ETL
- **Idempotência:** todos os carregamentos usam `INSERT ... ON CONFLICT DO UPDATE` com chaves naturais. Reexecutar o job para a mesma data não duplica registros.
- **Proteção de curadoria manual:** o ETL nunca sobrescreve `provento.eh_extraordinario` quando `editado_manualmente = TRUE`, nem apaga `auditoria_manual.override_metricas`.
- **Isolamento de falhas:** cada coletor roda em bloco isolado com retry exponencial (`tenacity`/custom), timeout explícito e rate limit educado para scrapers. Se um scraper secundário quebrar por mudança de HTML, o job termina com status `PARCIAL`, registra o stack/erro em `etl_execucao` e preserva as demais cargas.
- **Circuit Breaker de qualidade:** variações absurdas de preço (> 50% em 1 dia sem evento corporativo) ou taxa NTN-B fora de `[0%, 20%]` são rejeitadas e logadas antes do commit.

---

## 7. Contratos da API REST (FastAPI)

- **Prefixo:** `/api/v1` (documentação automática em `/docs` e `/openapi.json`).
- **Serialização numérica:** todos os valores `Decimal` são serializados como `string` no JSON (ex.: `"34.850000"`) para eliminar perda de precisão em clientes HTTP.
- **Erros padronizados:** formato RFC 7807 (`detail`, `code`, `field_errors`).

| Grupo | Método & Rota | Finalidade |
| :--- | :--- | :--- |
| **Probes (K8s)** | `GET /healthz` | Liveness probe (processo vivo). |
| | `GET /readyz` | Readiness probe (valida conectividade com PostgreSQL via `SELECT 1`). |
| **Ativos & Motor** | `GET /api/v1/ativos` | Lista ativos monitorados com último estado, Preço-Teto, MS e dias desde auditoria. |
| | `POST /api/v1/ativos` | Cadastra novo ativo BESST (ticker, CNPJ, setor, subsegmento, peso alvo, tag along). |
| | `PATCH /api/v1/ativos/{ticker}` | Atualiza metadados (`peso_alvo`, `subsegmento`, `ativo_monitorado`, `tag_along`). |
| | `GET /api/v1/ativos/{ticker}/analise` | Executa/retorna diagnóstico completo dos Estágios 1 e 2 (regras verdes/vermelhas, série 5 anos, corte payout, corte IQR, $DPA_{proj}$, $Y_{alvo}$, $P_{teto}$). |
| **Revisão (`RN-26`)** | `GET /api/v1/ativos/{ticker}/auditorias` | Histórico de revisões trimestrais do ativo. |
| | `POST /api/v1/ativos/{ticker}/auditorias` | Registra auditoria trimestral (`tese_ativa`, `flags_quarentena`, `override_metricas`, `observacoes`) e renova a janela de 100 dias. |
| **Proventos & Calendário** | `GET /api/v1/proventos?ticker=...` | Lista proventos históricos com valor bruto, líquido e flag extraordinária. |
| | `PATCH /api/v1/proventos/{id}` | Marca/desmarca `eh_extraordinario` e `motivo_extraordinario` (`RN-08`). |
| | `GET /api/v1/calendario-dividendos` | Matriz 12 meses por ativo (base `data_pagamento`), meses habituais (`RN-31`) e lacunas de cobertura. |
| **Carteira (Livro)** | `GET /api/v1/carteira/resumo` | Posição atual derivada, pesos por ativo/setor (`RN-27`), saldo Caixa Selic (`RN-28`) e dividendos recebidos no mês anterior. |
| | `GET /api/v1/carteira/lancamentos` | Extrato paginado do livro de lançamentos. |
| | `POST /api/v1/carteira/lancamentos` | Registra compra, venda, evento corporativo, provento creditado ou movimentação no Caixa Selic. |
| | `DELETE /api/v1/carteira/lancamentos/{id}` | Estorna lançamento incorreto. |
| **Alocação Mensal** | `POST /api/v1/alocacao/simular` | Recebe `aporte_novo` (e flags para somar `dividendos_mes_anterior` / `usar_caixa_selic`); retorna recomendação (até 2 ativos com quantidade inteira e scores $S_i$, ou 100% Tesouro Selic) priorizando cobertura dos 12 meses (`RN-35`). |
| | `GET /api/v1/alocacao/sugestao-carteira-12m` | Retorna carteira BESST 100% privada sugerida automaticamente (6 a 8 emissores únicos) cobrindo os 12 meses (`RN-34`, `RN-35`). |
| | `POST /api/v1/alocacao/aplicar-pesos-sugeridos` | Aplica os pesos-alvo da carteira sugerida diretamente na tabela `ativo`. |
| **Configurações & ETL** | `GET /api/v1/configuracoes` | Lista parâmetros globais. |
| | `PUT /api/v1/configuracoes/{chave}` | Atualiza parâmetro global (ex.: `aliquota_ir_jcp`, `piso_mensal_dividendos`). |
| | `GET /api/v1/macro/ntnb` | Retorna a última taxa real da NTN-B registrada. |
| | `PUT /api/v1/macro/ntnb` | Atualiza manualmente a taxa real da NTN-B (`RN-14`). |
| | `POST /api/v1/etl/executar` | Dispara execução sob demanda de um ou todos os coletores (`health`, `seed_demo`, `sync_real`, `diario`, `ntnb`, `mercado`, `cvm`, `setorial`, `fundamentalista`, `all`). |
| | `GET /api/v1/etl/status` | Histórico das últimas execuções ETL e status por fonte (`SUCESSO`/`PARCIAL`/`ERRO`). |

---

## 8. Interface v1 (Streamlit)

A interface (`src/ui/`) organiza-se em 5 telas, consumindo exclusivamente a API REST via `httpx`:
1. **Radar BESST:** tabela principal com semáforo dos 4 estados (`APROVADO_APORTE`, `AGUARDAR_PRECO`, `BLOQUEADO_REVISAO`, `QUARENTENA_REVISAO`), $P_{atual}$, $P_{teto}$, Margem de Segurança e drawer com o detalhamento completo do funil.
2. **Aporte Mensal:** formulário para informar o aporte novo do mês (já exibindo dividendos recebidos no mês anterior e saldo em Caixa Selic), tabela explicando o Score $S_i$ de cada candidato, instrução final (até 2 ativos ou Tesouro Selic) e botão para gravar os lançamentos de compra após execução na corretora.
3. **Calendário 12 Meses:** heatmap `Ativo × Mês (Jan–Dez)` baseado na data de pagamento, destacando meses descobertos e cobertura da âncora mensal (`RN-32`).
4. **Carteira & Lançamentos:** posição atual, barras de concentração vs. tetos de 20% por ativo e 35% por setor (`RN-27`), saldo do Caixa de Oportunidade e formulário/extrato do livro de lançamentos.
5. **Auditoria Trimestral & Operação:** fila de ativos próximos de expirar os 100 dias (`RN-26`), formulário de checklist qualitativo + override de métricas setoriais, edição de proventos extraordinários (`RN-08`), parâmetros globais (`RN-06`) e painel de saúde dos coletores ETL.

---

## 9. Configuração (12-Factor) e Observabilidade

- **Configuração via ambiente (`src/config.py`):** `DATABASE_URL`, `API_BASE_URL`, `BRAPI_TOKEN` (opcional), `LOG_LEVEL`, `ETL_TIMEOUT_SECONDS`, `ETL_USER_AGENT`. Nenhum segredo ou parâmetro hardcoded no código.
- **Logs estruturados (JSON):** emitidos em `stdout` com `timestamp`, `level`, `service`, `event`, `ticker`/`job` e `duration_ms`, facilitando leitura tanto no `docker compose logs` quanto em stacks Kubernetes.
- **Auditoria de decisão:** cada simulação ou atualização de avaliação pode persistir `snapshot_avaliacao` explicando exatamente qual regra (`RN-xx`) aprovou, bloqueou ou colocou o ativo em quarentena.

---

## 10. Estratégia de Testes e Deploy

### 10.1. Pirâmide de Testes (`pytest`)
1. **Testes Unitários (`tests/unit/`):** cobertura obrigatória de todas as regras `RN-01` a `RN-33` com casos de borda exatos em `Decimal` (ex.: JCP líquido com troca de alíquota, provento extraordinário descartado, payout acima de 110%, outlier cortado por IQR, ROE < 10% por 1 vs. 2 trimestres, 100 vs. 101 dias de auditoria, alocação batendo no teto de 20% ou 35%, nenhum ativo abaixo do Preço-Teto retornando Tesouro Selic).
2. **Testes de Integração (`tests/integration/`):** executam o Flyway contra um PostgreSQL 16 real (container efêmero/Docker) e validam todas as queries SQL de `src/repository/` e a derivação do livro de lançamentos (`ADR-002`).
3. **Testes de Contrato API (`tests/api/`):** validam status HTTP, serialização `Decimal` como string e probes `/healthz` e `/readyz`.
4. **Testes de Parsers ETL (`tests/etl/`):** validam transformações CVM, Tesouro Direto, `brapi.dev` e scrapers contra payloads gravados em fixtures (100% determinísticos e offline).

### 10.2. Topologia Local (Docker Compose) e Kubernetes (`deploy/k8s/`)

| Componente | Docker Compose (Dia a dia) | Kubernetes (`deploy/k8s/` — validado no KinD) |
| :--- | :--- | :--- |
| **PostgreSQL 16** | Service `postgres` com volume nomeado + `healthcheck` (`pg_isready`) | `StatefulSet` + `PersistentVolumeClaim` + `Service` interno |
| **Flyway** | Service `flyway` (`depends_on: postgres: service_healthy`), executa `migrate` e encerra | `Job` / `initContainer` montando migrations |
| **FastAPI** | Service `api` (porta `8000`), `depends_on: flyway: service_completed_successfully` | `Deployment` + `Service` + `livenessProbe` (`/healthz`) + `readinessProbe` (`/readyz`) + `ConfigMap`/`Secret` |
| **Streamlit** | Service `ui` (porta `8501`), consome `http://api:8000` | `Deployment` + `Service` (porta `8501`), consome DNS interno da API |
| **ETL** | Service `etl` (profile `etl`, disparo sob demanda `docker compose run --rm etl`) | `CronJob` diário (`0 22 * * 1-5` UTC ≈ 19h BRT) + `CronJob` semanal CVM/setorial |
