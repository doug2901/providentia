-- V4__calibrar_yield_alvo.sql
-- RN-14: Calibra spread_risco_equity para 1,0% e adiciona teto máximo yield_alvo_maximo (8,0%).

UPDATE configuracao_global
SET valor_numerico = 0.010000,
    descricao = 'Prêmio de risco de equity somado à taxa real da NTN-B longa (RN-14).',
    atualizado_em = now()
WHERE chave = 'spread_risco_equity';

INSERT INTO configuracao_global (chave, valor_numerico, valor_texto, descricao)
VALUES (
    'yield_alvo_maximo',
    0.080000,
    NULL,
    'Teto máximo do Yield Alvo dinâmico para evitar corte excessivo do Preço-Teto em juro real extremo (RN-14).'
)
ON CONFLICT (chave) DO UPDATE
SET valor_numerico = EXCLUDED.valor_numerico,
    descricao = EXCLUDED.descricao,
    atualizado_em = now();
