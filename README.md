# Providentia

Sistema de análise e gestão de carteira previdenciária (**Metodologia Barsi / Matriz BESST**), com cálculo de **Preço-Teto dinâmico ancorado na NTN-B**, blindagem contra dividendos extraordinários, controle de concentração e alocação mensal voltada para fluxo contínuo de dividendos.

O projeto opera **100% em containers Docker** (nada precisa ser instalado na máquina local) e mantém precisão financeira absoluta com `Decimal` no Python e `NUMERIC(18,6)` no PostgreSQL.

**Documentação de referência:**
- Regras de negócio (`RN-01` a `RN-35`): [docs/01-regras-negocio.md](docs/01-regras-negocio.md)
- Arquitetura técnica (SDD): [docs/02-sdd-arquitetura.md](docs/02-sdd-arquitetura.md)
- Decisões arquiteturais (ADRs): [ADR-001 (Flyway)](docs/adr/001-flyway-vs-alembic.md) · [ADR-002 (psycopg v3)](docs/adr/002-psycopg-v3-vs-orm.md) · [ADR-003 (Docker/K8s, FastAPI & Streamlit)](docs/adr/003-docker-compose-k8s-fastapi-streamlit.md)

---

## Pré-requisitos

- **Docker** e **Docker Compose** (v2+)

Nenhuma instalação local de Python, PostgreSQL ou Flyway é necessária.

---

## Subindo o ambiente (Quick Start)

1. Copie o arquivo de variáveis de ambiente (ajuste `BRAPI_TOKEN` se quiser aumentar o limite da API gratuita `brapi.dev` — opcional):

   ```bash
   cp .env.example .env
   ```

2. Suba todos os serviços (PostgreSQL 16, migrations Flyway `V1` e `V2`, FastAPI e Streamlit):

   ```bash
   docker compose up -d --build
   ```

3. Popule a base com **dados 100% reais** da B3 (catálogo automático BESST de 29 tickers — excluindo estatais pela `RN-34` — com NTN-B do Tesouro Direto, 10 anos de balanços da CVM e cotações/proventos/fundamentos do Yahoo Finance):

   ```bash
   docker compose run --rm etl --job sync_real
   ```

4. Acesse no navegador:
   - **Dashboard Streamlit:** http://localhost:8501
   - **API REST / OpenAPI (Swagger):** http://localhost:8000/docs

---

## Fluxo de uso no dia a dia

### 1. Rotina diária e semanal (atualização de dados)

Você pode atualizar os dados pela aba **Auditoria & Operação → Operação ETL** no Streamlit ou diretamente via CLI em container:

```bash
# Sincroniza o catálogo BESST + Tesouro Direto + CVM (10 anos) + Yahoo Finance
docker compose run --rm etl --job sync_real

# Atualiza taxa NTN-B (Tesouro Direto) + cotações/ADTV/proventos/indicadores (Yahoo Finance)
docker compose run --rm etl --job diario

# Atualiza balanços anuais (CVM DFP) + indicadores complementares
docker compose run --rm etl --job fundamentalista

# Executa todos os coletores (ntnb, mercado, cvm e setorial)
docker compose run --rm etl --job all
```

Jobs individuais disponíveis em `--job`: `health`, `seed_demo`, `sync_real`, `reset_e_sync_real`, `ntnb`, `mercado`, `cvm`, `setorial`, `diario`, `fundamentalista`, `all`.

> Falhas em um ticker ou scraper secundário não interrompem os demais coletores; o resultado fica registrado em **Auditoria & Operação → Operação ETL** (`SUCESSO`, `PARCIAL` ou `ERRO`).

### 2. Rotina mensal (dia do aporte)

1. **Radar BESST**
   - Confira o semáforo dos ativos:
     - `🟢 APROVADO_APORTE`: fundamentos ok, revisão trimestral em dia (`<= 100` dias) e cotação `<=` Preço-Teto.
     - `🟡 AGUARDAR_PRECO`: fundamentos ok, mas cotação acima do Preço-Teto (manter em carteira, não comprar).
     - `🟠 BLOQUEADO_REVISAO`: revisão trimestral vencida (`> 100` dias) ou dado setorial obrigatório ausente.
     - `🔴 QUARENTENA_REVISAO`: violou algum gatilho vermelho setorial ou tese inativa (analisar saída).
   - Use o painel de **Diagnóstico Completo** para inspecionar os cortes de payout (110%), IQR e a trava de sustentabilidade do LPA 12m.
2. **Calendário 12m**
   - Verifique meses descobertos na carteira (baseado na **data de pagamento**, regra `>= 2` dos últimos 3 anos — `RN-30`/`RN-31`) e se a âncora mensal (`RN-32`) está ativa.
3. **Aporte Mensal**
   - Informe o aporte novo do mês e escolha se deseja somar os **dividendos recebidos no mês anterior** e/ou usar o **saldo do Caixa Selic**.
   - Clique em **Simular Alocação**: o motor calcula o Score $S_i$ (margem de segurança, gap de peso alvo e cobertura de meses descobertos), respeita os tetos de 20% por ativo / 35% por setor (`RN-27`) e divide em até **2 ativos** (`RN-33`).
   - Se nenhum ativo estiver aprovado abaixo do Preço-Teto, o sistema direciona 100% para o **Caixa de Oportunidade (Tesouro Selic — `RN-28`)**.
   - Após executar as ordens na corretora, clique em **Registrar Compras no Livro** (mantendo marcada a opção de registrar o `APORTE_CAIXA` para preservar a coerência do saldo Selic).
4. **Carteira**
   - Registre **proventos creditados** (`PROVENTO_CREDITADO`), rendimentos Selic (`RENDIMENTO_SELIC`), aportes/resgates de caixa e eventos corporativos (`BONIFICACAO`, `DESDOBRAMENTO`, `GRUPAMENTO`).
   - Acompanhe os gráficos de concentração frente aos tetos de 20% por ativo e 35% por setor.

### 3. Rotina trimestral (pós-temporada de balanços)

Na tela **Auditoria & Operação**:

1. **Revisão Trimestral (`RN-26`)**
   - Priorize ativos marcados como *Nunca revisado*, *Vencido (> 100d)* ou *Atenção (>= 80d)*.
   - Após ler o release de resultados, marque o checklist de gatilhos qualitativos (`flags_quarentena`), informe `override_metricas` em JSON se algum indicador setorial precisar de correção manual (ex.: Basileia ou prazo de concessão) e salve para renovar a janela de 100 dias.
2. **Proventos & Extraordinários (`RN-08`)**
   - Marque como **extraordinário** qualquer dividendo/JCP não recorrente anunciado em Fato Relevante. Proventos editados manualmente ficam protegidos contra sobrescrita do ETL.
3. **Parâmetros & NTN-B**
   - Ajuste parâmetros globais (`aliquota_ir_jcp`, `yield_piso_barsi`, `spread_risco_equity`, `peso_max_ativo`, `peso_max_setor`, `piso_mensal_dividendos`, etc.) ou atualize manualmente a taxa real da NTN-B quando necessário.

---

## Comandos úteis (operação e QA em container)

```bash
# Status e logs dos serviços
docker compose ps
docker compose logs -f api ui

# Checar conectividade do ETL com o banco
docker compose run --rm --no-deps etl --job health

# Suíte de testes (unitários, integração Postgres+Flyway, API, UI e ETL offline)
docker compose run --rm test pytest -v

# Linter e checagem de tipos estrita
docker compose run --rm --no-deps test ruff check src tests
docker compose run --rm --no-deps test mypy src/domain src/repository src/services src/api src/etl src/ui/api_client.py src/ui/formatting.py

# Console psql direto no container do banco
docker compose exec postgres psql -U providentia -d providentia

# Parar containers mantendo os dados salvos no volume
docker compose down

# ATENÇÃO: remove containers E o volume do PostgreSQL (apaga todos os dados)
docker compose down -v
```

---

## Deploy em Kubernetes (KinD)

Os manifestos Kubernetes prontos para uso local (`StatefulSet` PostgreSQL, `Job` Flyway, `Deployments` da API e UI com probes e `CronJobs` diário/fundamentalista do ETL) estão em `deploy/k8s/`. Consulte o passo a passo completo em [deploy/k8s/README.md](deploy/k8s/README.md).
