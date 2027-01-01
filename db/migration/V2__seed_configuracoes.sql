-- V2__seed_configuracoes.sql
-- Parâmetros globais parametrizáveis conforme docs/01-regras-negocio.md (RN-04, RN-05, RN-06, RN-14, RN-26, RN-27, RN-33).

INSERT INTO configuracao_global (chave, valor_numerico, valor_texto, descricao)
VALUES
    (
        'aliquota_ir_jcp',
        0.175000,
        NULL,
        'Alíquota de IR sobre JCP para normalização líquida de proventos (RN-06).'
    ),
    (
        'yield_piso_barsi',
        0.060000,
        NULL,
        'Piso clássico de Dividend Yield mínimo exigido na metodologia Barsi (RN-14).'
    ),
    (
        'spread_risco_equity',
        0.020000,
        NULL,
        'Prêmio de risco de equity somado à taxa real da NTN-B longa (RN-14).'
    ),
    (
        'adtv_minimo',
        5000000.000000,
        NULL,
        'Volume médio diário mínimo negociado nos últimos 21 pregões em R$ (RN-04).'
    ),
    (
        'tag_along_minimo',
        0.800000,
        NULL,
        'Tag Along mínimo exigido para elegibilidade de governança (RN-05).'
    ),
    (
        'dias_max_auditoria',
        100.000000,
        NULL,
        'Prazo máximo em dias sem revisão trimestral manual antes de bloquear aportes (RN-26).'
    ),
    (
        'peso_max_ativo',
        0.200000,
        NULL,
        'Peso máximo alvo permitido por ativo individual na carteira (RN-27).'
    ),
    (
        'peso_max_setor',
        0.350000,
        NULL,
        'Peso máximo alvo permitido por setor BESST na carteira (RN-27).'
    ),
    (
        'max_ativos_aporte_mes',
        2.000000,
        NULL,
        'Número máximo de ativos que recebem divisão do aporte mensal (RN-33).'
    ),
    (
        'piso_mensal_dividendos',
        0.000000,
        NULL,
        'Piso mensal desejado em R$ para cálculo de Cobertura_i (0 = exige ao menos 1 pagador habitual por mês).'
    )
ON CONFLICT (chave) DO NOTHING;
