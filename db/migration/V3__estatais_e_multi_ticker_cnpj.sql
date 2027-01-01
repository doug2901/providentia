-- V3__estatais_e_multi_ticker_cnpj.sql
-- RN-34: Exclusão estrita de empresas estatais do portfólio previdenciário.
-- Suporte a múltiplos tickers/classes (ex.: ITUB3/ITUB4, BBDC3/BBDC4) compartilhando o mesmo CNPJ.

ALTER TABLE ativo
    ADD COLUMN IF NOT EXISTS eh_estatal BOOLEAN NOT NULL DEFAULT FALSE;

DROP INDEX IF EXISTS uq_ativo_cnpj;

CREATE INDEX IF NOT EXISTS idx_ativo_cnpj
    ON ativo (cnpj)
    WHERE cnpj IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_ativo_privado_monitorado
    ON ativo (setor_besst, ticker)
    WHERE ativo_monitorado = TRUE AND eh_estatal = FALSE;
