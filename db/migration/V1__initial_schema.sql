-- V1__initial_schema.sql
-- Schema inicial do Providentia (PostgreSQL 16 + Flyway — ADR-001)
-- Precisão financeira absoluta: NUMERIC(18,6) para valores/quantidades e NUMERIC(10,6) para taxas/múltiplos.

CREATE TABLE configuracao_global (
    chave          VARCHAR(64)    PRIMARY KEY,
    valor_numerico NUMERIC(18,6),
    valor_texto    TEXT,
    descricao      TEXT           NOT NULL,
    atualizado_em  TIMESTAMPTZ    NOT NULL DEFAULT now(),
    CONSTRAINT chk_config_valor_presente
        CHECK (valor_numerico IS NOT NULL OR valor_texto IS NOT NULL)
);

CREATE TABLE macro_ntnb_diaria (
    data_referencia DATE           PRIMARY KEY,
    titulo          VARCHAR(64)    NOT NULL,
    taxa_real_anual NUMERIC(10,6)  NOT NULL CHECK (taxa_real_anual >= 0 AND taxa_real_anual <= 1),
    fonte           VARCHAR(32)    NOT NULL,
    coletado_em     TIMESTAMPTZ    NOT NULL DEFAULT now()
);

CREATE TABLE ativo (
    id                           BIGINT         GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    ticker                       VARCHAR(16)    NOT NULL UNIQUE,
    cnpj                         VARCHAR(18),
    nome                         VARCHAR(120)   NOT NULL,
    setor_besst                  VARCHAR(16)    NOT NULL
        CHECK (setor_besst IN ('BANCOS', 'ENERGIA', 'SANEAMENTO', 'SEGUROS', 'TELECOM')),
    subsegmento                  VARCHAR(32),
    tipo_acao                    VARCHAR(8)     NOT NULL
        CHECK (tipo_acao IN ('ON', 'PN', 'UNIT')),
    tag_along                    NUMERIC(10,6)  NOT NULL
        CHECK (tag_along >= 0 AND tag_along <= 1),
    peso_alvo                    NUMERIC(10,6)  NOT NULL DEFAULT 0
        CHECK (peso_alvo >= 0 AND peso_alvo <= 0.200000),
    ativo_monitorado             BOOLEAN        NOT NULL DEFAULT TRUE,
    tese_ativa                   BOOLEAN        NOT NULL DEFAULT TRUE,
    data_ultima_auditoria_manual DATE,
    notas_auditoria              TEXT,
    criado_em                    TIMESTAMPTZ    NOT NULL DEFAULT now(),
    atualizado_em                TIMESTAMPTZ    NOT NULL DEFAULT now(),
    CONSTRAINT chk_ativo_ticker_upper CHECK (ticker = UPPER(BTRIM(ticker)) AND LENGTH(ticker) >= 4)
);

CREATE UNIQUE INDEX uq_ativo_cnpj
    ON ativo (cnpj)
    WHERE cnpj IS NOT NULL;

CREATE INDEX idx_ativo_monitorado
    ON ativo (setor_besst, ticker)
    WHERE ativo_monitorado = TRUE;

CREATE TABLE mercado_cotacao_diaria (
    id               BIGINT         GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    ativo_id         BIGINT         NOT NULL REFERENCES ativo (id) ON DELETE CASCADE,
    data_pregao      DATE           NOT NULL,
    preco_fechamento NUMERIC(18,6)  NOT NULL CHECK (preco_fechamento > 0),
    adtv_21d         NUMERIC(18,6)  NOT NULL CHECK (adtv_21d >= 0),
    fonte            VARCHAR(32)    NOT NULL,
    coletado_em      TIMESTAMPTZ    NOT NULL DEFAULT now(),
    CONSTRAINT uq_cotacao_ativo_data UNIQUE (ativo_id, data_pregao)
);

CREATE INDEX idx_cotacao_ativo_data_desc
    ON mercado_cotacao_diaria (ativo_id, data_pregao DESC);

CREATE TABLE provento (
    id                    BIGINT         GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    ativo_id              BIGINT         NOT NULL REFERENCES ativo (id) ON DELETE CASCADE,
    tipo                  VARCHAR(16)    NOT NULL CHECK (tipo IN ('DIVIDENDO', 'JCP')),
    data_com              DATE           NOT NULL,
    data_pagamento        DATE           NOT NULL,
    valor_bruto_ajustado  NUMERIC(18,6)  NOT NULL CHECK (valor_bruto_ajustado > 0),
    valor_bruto_original  NUMERIC(18,6)  CHECK (valor_bruto_original IS NULL OR valor_bruto_original > 0),
    fator_ajuste          NUMERIC(18,6)  NOT NULL DEFAULT 1 CHECK (fator_ajuste > 0),
    eh_extraordinario     BOOLEAN        NOT NULL DEFAULT FALSE,
    motivo_extraordinario TEXT,
    editado_manualmente   BOOLEAN        NOT NULL DEFAULT FALSE,
    fonte                 VARCHAR(32)    NOT NULL,
    atualizado_em         TIMESTAMPTZ    NOT NULL DEFAULT now(),
    CONSTRAINT uq_provento_natural UNIQUE (ativo_id, tipo, data_com, data_pagamento)
);

CREATE INDEX idx_provento_recorrente_pag
    ON provento (ativo_id, data_pagamento)
    WHERE eh_extraordinario = FALSE;

CREATE TABLE balanco_anual (
    id                       BIGINT         GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    ativo_id                 BIGINT         NOT NULL REFERENCES ativo (id) ON DELETE CASCADE,
    ano_fiscal               SMALLINT       NOT NULL CHECK (ano_fiscal BETWEEN 1990 AND 2100),
    lucro_liquido_recorrente NUMERIC(18,6),
    lpa_recorrente           NUMERIC(18,6),
    proventos_brutos_totais  NUMERIC(18,6)  CHECK (proventos_brutos_totais IS NULL OR proventos_brutos_totais >= 0),
    acoes_totais             NUMERIC(18,6)  CHECK (acoes_totais IS NULL OR acoes_totais > 0),
    fonte                    VARCHAR(32)    NOT NULL,
    coletado_em              TIMESTAMPTZ    NOT NULL DEFAULT now(),
    CONSTRAINT uq_balanco_ativo_ano UNIQUE (ativo_id, ano_fiscal)
);

CREATE TABLE indicador_trimestral (
    id                           BIGINT         GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    ativo_id                     BIGINT         NOT NULL REFERENCES ativo (id) ON DELETE CASCADE,
    ano                          SMALLINT       NOT NULL CHECK (ano BETWEEN 1990 AND 2100),
    trimestre                    SMALLINT       NOT NULL CHECK (trimestre BETWEEN 1 AND 4),
    data_referencia              DATE           NOT NULL,
    -- Métricas comuns
    lpa_12m                      NUMERIC(18,6),
    roe                          NUMERIC(10,6),
    p_vp                         NUMERIC(10,6),
    p_vp_media_5a                NUMERIC(10,6),
    divida_liquida_ebitda        NUMERIC(10,6),
    margem_ebitda                NUMERIC(10,6),
    capex_receita                NUMERIC(10,6),
    fcl_12m                      NUMERIC(18,6),
    proventos_pagos_12m          NUMERIC(18,6),
    -- Bancos (RN-16 / RN-17)
    indice_basileia              NUMERIC(10,6),
    inadimplencia_90d            NUMERIC(10,6),
    pdd_sobre_carteira           NUMERIC(10,6),
    pdd_tendencia                VARCHAR(16)
        CHECK (pdd_tendencia IS NULL OR pdd_tendencia IN ('ESTAVEL', 'DECRESCENTE', 'CRESCENTE')),
    -- Energia Elétrica (RN-18 / RN-19)
    prazo_medio_concessao_anos   NUMERIC(10,6),
    dividendo_financiado_divida  BOOLEAN,
    -- Saneamento (RN-20 / RN-21)
    indice_perdas_distribuicao   NUMERIC(10,6),
    reajuste_tarifario_regular   BOOLEAN,
    aderente_universalizacao     BOOLEAN,
    -- Seguros (RN-22 / RN-23)
    indice_combinado             NUMERIC(10,6),
    sinistralidade               NUMERIC(10,6),
    crescimento_real_premios     NUMERIC(10,6),
    -- Telecomunicações (RN-24 / RN-25)
    arpu                         NUMERIC(18,6),
    churn                        NUMERIC(10,6),
    -- Rastreabilidade por métrica
    fonte_map                    JSONB          NOT NULL DEFAULT '{}'::jsonb,
    coletado_em                  TIMESTAMPTZ    NOT NULL DEFAULT now(),
    CONSTRAINT uq_indicador_ativo_periodo UNIQUE (ativo_id, ano, trimestre)
);

CREATE INDEX idx_indicador_ativo_periodo_desc
    ON indicador_trimestral (ativo_id, ano DESC, trimestre DESC);

CREATE TABLE auditoria_manual (
    id                BIGINT         GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    ativo_id          BIGINT         NOT NULL REFERENCES ativo (id) ON DELETE CASCADE,
    data_auditoria    DATE           NOT NULL,
    tese_ativa        BOOLEAN        NOT NULL,
    flags_quarentena  JSONB          NOT NULL DEFAULT '{}'::jsonb,
    override_metricas JSONB          NOT NULL DEFAULT '{}'::jsonb,
    observacoes       TEXT,
    criado_em         TIMESTAMPTZ    NOT NULL DEFAULT now()
);

CREATE INDEX idx_auditoria_ativo_data_desc
    ON auditoria_manual (ativo_id, data_auditoria DESC, id DESC);

CREATE TABLE carteira_lancamento (
    id             BIGINT         GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    ativo_id       BIGINT         REFERENCES ativo (id) ON DELETE RESTRICT,
    data_evento    DATE           NOT NULL,
    tipo_evento    VARCHAR(24)    NOT NULL CHECK (
        tipo_evento IN (
            'COMPRA',
            'VENDA',
            'BONIFICACAO',
            'DESDOBRAMENTO',
            'GRUPAMENTO',
            'PROVENTO_CREDITADO',
            'APORTE_CAIXA',
            'RESGATE_CAIXA',
            'RENDIMENTO_SELIC'
        )
    ),
    quantidade     NUMERIC(18,6)  NOT NULL DEFAULT 0 CHECK (quantidade >= 0),
    preco_unitario NUMERIC(18,6)  NOT NULL DEFAULT 0 CHECK (preco_unitario >= 0),
    valor_total    NUMERIC(18,6)  NOT NULL DEFAULT 0 CHECK (valor_total >= 0),
    fator_evento   NUMERIC(18,6)  CHECK (fator_evento IS NULL OR fator_evento > 0),
    observacao     TEXT,
    criado_em      TIMESTAMPTZ    NOT NULL DEFAULT now(),
    CONSTRAINT chk_lancamento_ativo_por_tipo CHECK (
        (tipo_evento IN ('APORTE_CAIXA', 'RESGATE_CAIXA', 'RENDIMENTO_SELIC') AND ativo_id IS NULL)
        OR (tipo_evento NOT IN ('APORTE_CAIXA', 'RESGATE_CAIXA', 'RENDIMENTO_SELIC') AND ativo_id IS NOT NULL)
    )
);

CREATE INDEX idx_lancamento_data
    ON carteira_lancamento (data_evento, id);

CREATE INDEX idx_lancamento_ativo
    ON carteira_lancamento (ativo_id, data_evento)
    WHERE ativo_id IS NOT NULL;

CREATE TABLE etl_execucao (
    id                 BIGINT       GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    job_nome           VARCHAR(64)  NOT NULL,
    fonte              VARCHAR(32)  NOT NULL,
    iniciado_em        TIMESTAMPTZ  NOT NULL DEFAULT now(),
    finalizado_em      TIMESTAMPTZ,
    status             VARCHAR(16)  NOT NULL
        CHECK (status IN ('EM_EXECUCAO', 'SUCESSO', 'PARCIAL', 'ERRO')),
    registros_afetados INTEGER      NOT NULL DEFAULT 0 CHECK (registros_afetados >= 0),
    erro_detalhe       JSONB
);

CREATE INDEX idx_etl_execucao_iniciado_desc
    ON etl_execucao (iniciado_em DESC);

CREATE TABLE snapshot_avaliacao (
    id               BIGINT         GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    ativo_id         BIGINT         NOT NULL REFERENCES ativo (id) ON DELETE CASCADE,
    executado_em     TIMESTAMPTZ    NOT NULL DEFAULT now(),
    data_referencia  DATE           NOT NULL,
    estado           VARCHAR(24)    NOT NULL CHECK (
        estado IN (
            'APROVADO_APORTE',
            'AGUARDAR_PRECO',
            'BLOQUEADO_REVISAO',
            'QUARENTENA_REVISAO'
        )
    ),
    dpa_proj         NUMERIC(18,6),
    yield_alvo       NUMERIC(10,6),
    preco_teto       NUMERIC(18,6),
    preco_atual      NUMERIC(18,6),
    margem_seguranca NUMERIC(10,6),
    motivos          JSONB          NOT NULL DEFAULT '[]'::jsonb
);

CREATE INDEX idx_snapshot_ativo_exec_desc
    ON snapshot_avaliacao (ativo_id, executado_em DESC);
