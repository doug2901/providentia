# Especificação de Regras de Negócio — Sistema de Carteira Previdenciária (Metodologia Barsi)

**Versão:** 1.0  
**Escopo:** Motor de Avaliação Fundamentalista, Preço-Teto Dinâmico, Blindagem de Risco e Alocação Mensal para Fluxo Contínuo de Dividendos.  
**Usuário-Alvo:** Uso individual (Investidor Pessoa Física — B3).

---

## 1. Filosofia Central e Premissas do Sistema

O sistema tem como objetivo automatizar a seleção, o monitoramento e a decisão de aporte mensal em ações geradoras de renda passiva na Bolsa Brasileira (B3), seguindo a filosofia de Luiz Barsi Filho adaptada ao cenário macroeconômico brasileiro:

1. **Foco em Quantidade de Ações, não em Cotação:** Quedas de preço em empresas sólidas são tratadas como oportunidades de acelerar o acúmulo de ações com maior *Dividend Yield* projetado.
2. **Fluxo Mensal Contínuo (12 Meses):** A arquitetura da carteira deve combinar pagadoras mensais recorrentes com pagadoras trimestrais e semestrais descasadas, garantindo entrada de caixa em todos os 12 meses do ano.
3. **Buy & Hold com Vigilância (Sem Giro Especulativo):** O sistema **nunca** gera ordens automáticas de venda por valorização de cotação. A saída de um ativo ocorre apenas mediante quebra estrutural de fundamentos (*Quarentena*).
4. **Custo de Oportunidade Real:** A taxa mínima de retorno exigida (*Yield Alvo*) não é estática em 6%; ela se ajusta dinamicamente ao juro real livre de risco (NTN-B).

---

## 2. Regras de Elegibilidade Universal (Camada 1 — Filtro Eliminatório)

Nenhum ativo pode ser comprado ou mantido sem revisão se violar os critérios básicos abaixo:

| Regra | Critério Técnico | Objetivo |
| :--- | :--- | :--- |
| **RN-01: Matriz BESST** | Pertencer exclusivamente a um dos 5 setores perenes: **B**ancos, **E**nergia Elétrica, **S**aneamento, **S**eguros ou **T**elecomunicações. | Eliminar empresas cíclicas, commodities puras, varejo e setores sem previsibilidade de caixa. |
| **RN-02: Histórico de Lucro** | Lucro líquido recorrente positivo em **pelo menos 8 dos últimos 10 anos** fechados. | Evitar empresas de recuperação (*turnaround*) ou com resultados erráticos. |
| **RN-03: Consistência de Proventos** | Pagamento de dividendos ou JCP ininterrupto nos **últimos 5 anos** fechados. | Garantir cultura de distribuição ao acionista minoritário. |
| **RN-04: Liquidez Mínima** | Volume médio diário negociado (ADTV 21d) ≥ **R\$ 5.000.000,00**. | Garantir facilidade de entrada e eventual saída sem *spread* excessivo. |
| **RN-05: Governança (Tag Along)** | Preferência por ações ordinárias (ON) ou Units/PN com *Tag Along* mínimo de 80% e histórico respeitoso com minoritários. | Proteção contra fechamento de capital ou troca de controle desfavorável. |
| **RN-34: Exclusão de Estatais** | `eh_estatal = FALSE` obrigatório. Empresas sob controle estatal direto ou indireto (ex.: `BBAS3`, `BRSR6`, `CMIG4`, `SAPR11`, `CSMG3`, `BBSE3`, `CXSE3`) são inelegíveis. | Eliminar risco político, interferência em dividendos/tarifas e alocação de capital não orientada ao acionista minoritário. |

---

## 3. Modelagem Matemática do Preço-Teto e Filtro de Recorrência

### 3.1. Normalização Líquida de Proventos
Todo evento de provento deve ser convertido para seu valor líquido efetivo no caixa do investidor antes de qualquer cálculo histórico:

$$
D_{liq, i} = \begin{cases} D_{bruto, i} & \text{se Tipo} = \text{Dividendo Isento} \\ D_{bruto, i} \cdot (1 - \tau_{ir}) & \text{se Tipo} = \text{JCP (Juros sobre Capital Próprio)} \end{cases}
$$

*   **RN-06:** A alíquota $\tau_{ir}$ deve ser parametrizada na tabela de configuração global do sistema (ex.: `0.175` ou conforme legislação vigente), nunca chumbada no código.
*   **RN-07:** Todos os valores históricos de proventos por ação devem estar ajustados por eventos corporativos (desdobramentos, grupamentos e bonificações).

### 3.2. Blindagem contra Dividendos Extraordinários (Não Recorrentes)
Para impedir que vendas de ativos, reversões de reservas ou lucros pontuais inflem artificialmente o Preço-Teto, o sistema aplica **três camadas de limpeza** na série histórica dos últimos 5 anos fechados ($t \in \{1..5\}$):

1. **RN-08 (Flag Explícita):** Proventos anunciados em Fato Relevante como extraordinários são descartados integralmente.
2. **RN-09 (Teto de Payout Histórico):** Para cada ano fechado $t$, se o total bruto distribuído superar $110\%$ do Lucro Líquido Recorrente do mesmo ano, o excedente é cortado.
3. **RN-10 (Filtro Estatístico IQR):** Sobre a série anual líquida dos últimos 5 anos, aplica-se o corte interquartil (*winsorization*):

$$
D_{ajustado, t} = \min\left(D_{liq, t},\; Q_3 + 1.5 \cdot (Q_3 - Q_1)\right)
$$

### 3.3. Cálculo do DPA Projetado e Preço-Teto Dinâmico
*   **RN-11 (Janela Fechada):** O cálculo da média histórica utiliza apenas os últimos **5 anos fiscais completos** (`ano_atual - 5` até `ano_atual - 1`), evitando a distorção de anos correntes incompletos.
*   **RN-12 (Média Ponderada Conservadora):** Atribui-se peso crescente aos anos mais recentes ($w = [1, 2, 3, 4, 5]$):

$$
DPA_{base} = \frac{\sum_{t=1}^{5} w_t \cdot D_{ajustado, t}}{\sum_{t=1}^{5} w_t}
$$

*   **RN-13 (Trava de Sustentabilidade Atual):** O DPA projetado não pode ultrapassar $110\%$ do Lucro por Ação recorrente dos últimos 12 meses ($LPA_{12m}$):

$$
DPA_{proj} = \min\left(DPA_{base},\; LPA_{12m} \cdot 1.10\right)
$$

*   **RN-14 (Yield Alvo Ancorado na NTN-B com Teto Calibrado):** O retorno mínimo exigido ($Y_{alvo}$) acompanha a taxa real do Tesouro IPCA+ longo ($r_{NTNB}$) acrescida de um prêmio de risco de *equity* ($\text{Spread}_{risco} = 1,0\%$), respeitando o piso clássico de Barsi ($6\%$) e o teto máximo calibrado ($8\%$):

$$
Y_{alvo} = \min\left(\max\left(0.06,\; r_{NTNB} + 0.01\right),\; 0.08\right)
$$

Os parâmetros `yield_piso_barsi`, `spread_risco_equity` e `yield_alvo_maximo` são configuráveis na tabela `configuracao_global`.

*   **RN-15 (Preço-Teto e Margem de Segurança):**

$$
P_{teto} = \frac{DPA_{proj}}{Y_{alvo}}
$$

$$
\text{Margem de Segurança (MS)} = \frac{P_{teto} - P_{atual}}{P_{teto}}
$$

---

## 4. Critérios Fundamentalistas por Setor (Camada 2 — Matriz BESST)

Cada ativo é validado por um motor específico do seu setor. A violação de um **Gatilho Vermelho** coloca o ativo imediatamente em estado de `QUARENTENA_REVISAO`.

### 4.1. Bancos
*   **Indicadores Monitorados:** ROE, Índice de Basileia, Inadimplência (> 90 dias / PDD sobre carteira) e P/VP.
*   **RN-16 (Sinal Verde):** $\text{ROE} \ge 14\%$, $\text{Basileia} \ge 13,0\%$ (quando disponível) e ($\text{P/VP} \le 1,5x$ **ou** abaixo da sua média histórica de 5 anos **ou** relação rentabilidade/preço $\text{ROE} / \text{P/VP} \ge 10\%$) e PDD estável/decrescente.
*   **RN-17 (Gatilho Vermelho — Quarentena):** $\text{ROE} < 10\%$ por 2 trimestres consecutivos; $\text{Basileia} < 11,5\%$; ou salto abrupto na inadimplência comprometendo o lucro recorrente.

### 4.2. Energia Elétrica
*   **Indicadores Monitorados:** Segmento (prioridade: Transmissão > Geração Hídrica > Distribuição), Dívida Líquida / EBITDA, Margem EBITDA e Prazo Médio das Concessões.
*   **RN-18 (Sinal Verde):** $\text{Dívida Líquida / EBITDA} \le 3,5x$ (tolerância até $3,8x$ exclusivamente para transmissoras puras com RAP previsível); $\text{Margem EBITDA} \ge 55\%$ (transmissão) ou $\ge 35\%$ (geração/integradas); vencimento médio das concessões $> 8$ anos.
*   **RN-19 (Gatilho Vermelho — Quarentena):** $\text{Dívida Líquida / EBITDA} > 4,0x$; vencimento de concessões relevantes em $< 4$ anos sem plano de renovação; ou pagamento de dividendos via aumento de dívida.

### 4.3. Saneamento
*   **Indicadores Monitorados:** Dívida Líquida / EBITDA, Índice de Perdas na Distribuição, CAPEX / Receita e cumprimento das metas de universalização (Marco Legal).
*   **RN-20 (Sinal Verde):** $\text{Dívida Líquida / EBITDA} \le 3,0x$; aplicação regular dos reajustes tarifários inflacionários pela agência reguladora; trajetória aderente às metas de universalização.
*   **RN-21 (Gatilho Vermelho — Quarentena):** $\text{Dívida Líquida / EBITDA} > 3,5x$; intervenção política bloqueando reajuste tarifário; ou risco regulatório de caducidade de contratos.

### 4.4. Seguros
*   **Indicadores Monitorados:** Índice Combinado ($\frac{\text{Sinistros} + \text{Despesas}}{\text{Prêmios Ganhos}}$), Sinistralidade isolada e ROE.
*   **RN-22 (Sinal Verde):** $\text{Índice Combinado} < 85\%$ (eficiência operacional); $\text{ROE} \ge 20\%$; crescimento real de prêmios emitidos.
*   **RN-23 (Gatilho Vermelho — Quarentena):** $\text{Índice Combinado} \ge 100\%$ (operação dando prejuízo técnico, sustentada apenas pelo resultado financeiro da Selic); ou perda de canal de distribuição exclusivo.

### 4.5. Telecomunicações
*   **Indicadores Monitorados:** Fluxo de Caixa Livre (FCL), Dívida Líquida / EBITDA, CAPEX / Receita e ARPU / Churn.
*   **RN-24 (Sinal Verde):** $\text{Dívida Líquida / EBITDA} \le 2,5x$; $\text{CAPEX / Receita} < 18\%$ (ciclo de investimento estabilizado); FCL positivo cobrindo $100\%$ dos proventos pagos.
*   **RN-25 (Gatilho Vermelho — Quarentena):** $\text{Dívida Líquida / EBITDA} > 3,0x$; ou FCL negativo recorrente devido à necessidade contínua de CAPEX pesado.

---

## 5. Blindagens Operacionais e Comportamentais (Camada 3)

Para mitigar os riscos de atraso contábil e viés humano na operação individual do sistema:

*   **RN-26 (Trava de Revisão Trimestral — Antídoto contra o Atraso da CVM):** Todo ativo possui um campo `data_ultima_auditoria_manual` e `tese_ativa` (booleano). Se passarem mais de **100 dias** sem que o usuário confirme que leu o último release de resultados e que não há fato relevante destrutivo (ex.: interferência estatal, fraude, perda de contrato), o sistema bloqueia automaticamente novos aportes no ativo até a revisão ser concluída.
*   **RN-27 (Gestão de Concentração e Risco):**
    *   Peso máximo alvo por ativo individual: **20%** da carteira.
    *   Peso máximo alvo por setor BESST: **35%** da carteira.
    *   Número alvo de ativos na carteira: entre **6 e 10 empresas** (diversificação suficiente para blindar erros individuais e cobrir os 12 meses sem pulverizar o acompanhamento).
*   **RN-28 (Regra do Caixa de Oportunidade):** Se, em determinado mês, **nenhum ativo** da carteira estiver aprovado abaixo do seu respectivo Preço-Teto dinâmico, o sistema proíbe a compra em Bolsa e instrui o direcionamento do aporte para liquidez diária pós-fixada (Tesouro Selic / LFT) até que surja margem de segurança.
*   **RN-29 (Distinção entre Pausar Aporte e Vender):**
    *   *Queda temporária de dividendos por ciclo de CAPEX (fundamentos intactos):* O $DPA_{proj}$ cai, o Preço-Teto recua e o ativo entra em `AGUARDAR_PRECO` (pausa de aportes, mantém posição).
    *   *Quebra de fundamento (Gatilho Vermelho):* Entra em `QUARENTENA_REVISAO` para análise de saída definitiva (venda gradual ou total).

---

## 6. Arquitetura do Fluxo Mensal de Dividendos e Algoritmo de Aporte

### 6.1. Mapeamento Dinâmico do Calendário (12 Meses)
*   **RN-30:** O sistema classifica os meses de pagamento de cada ativo com base na **Data de Pagamento (crédito em conta)**, e não na Data-Com.
*   **RN-31:** Um mês $m \in \{1..12\}$ é considerado "mês pagador habitual" de um ativo se houve crédito de proventos naquele mês em **pelo menos 2 dos últimos 3 anos**.
*   **RN-32 (Estrutura Base Recomendada para Cobertura Total — 100% Privada):** A carteira inicial deve conter obrigatoriamente (respeitando `RN-34`):
    *   *Âncora Mensal:* Pelo menos 1 banco privado pagador mensal (ex.: `ITUB4`/`ITUB3` ou `BBDC4`/`BBDC3`) para garantir pingos de caixa em todos os 12 meses.
    *   *Aceleradores Trimestrais/Semestrais:* Ativos privados descasados de Bancos (`ITSA4`, `SANB11`, `ABCB4`), Energia (`TAEE11`, `ISAE4`, `EGIE3`, `ALUP11`), Seguros (`PSSA3`), Telecom (`VIVT3`, `TIMS3`) e Saneamento (`SBSP3`) para gerar volume nos demais meses.
*   **RN-35 (Prioridade de Cobertura dos 12 Meses e Carteira Sugerida):** Enquanto houver meses descobertos na carteira (`|M_desc| > 0`), o alocador aplica bônus adicional à âncora mensal quando ausente e reserva pelo menos 1 vaga do aporte mensal ao candidato aprovado de maior cobertura/score (`Cobertura_i > 0`). O motor também gera automaticamente uma sugestão de carteira BESST 100% privada (6 a 8 emissores únicos, sem duplicar ON/PN do mesmo CNPJ) cobrindo os 12 meses do ano. Quando menos de 5 ativos privados elegíveis forem encontrados, o teto de 20% por ativo (`RN-27`) é preservado e o saldo complementar até 100% é explicitado em `peso_reserva_selic` (Caixa de Oportunidade / Tesouro Selic).

### 6.2. Fórmula de Priorização do Aporte Mensal
O valor disponível para aporte no mês ($V_{aporte}$) corresponde à soma do **aporte novo do salário/renda** + **dividendos recebidos no mês anterior**.

Para todos os ativos com status `APROVADO_APORTE`, calcula-se o Score de Prioridade $S_i$:

$$
S_i = \left( 0.60 \cdot \text{MS}_{norm, i} + 0.40 \cdot \text{Gap}_{norm, i} \right) \cdot \left(1 + 0.30 \cdot \text{Cobertura}_{i}\right)
$$

Onde:
*   $\text{MS}_{norm, i} = \min\left(\max\left(\frac{\text{MS}_i}{0.30},\; 0\right),\; 1\right)$ (Margem de Segurança normalizada até teto de 30%).
*   $\text{Gap}_{norm, i} = \min\left(\frac{\max(0,\; \text{PesoAlvo}_i - \text{PesoAtualPosAporte}_i)}{0.15},\; 1\right)$ (Distância para o peso alvo da carteira).
*   $\text{Cobertura}_i$: Proporção dos meses atualmente descobertos (ou abaixo do piso mensal desejado) que o ativo $i$ preenche historicamente.

*   **RN-33 (Concentração de Aporte):** O aporte mensal será dividido proporcionalmente ao Score entre no máximo **2 ativos** no mês, evitando pulverização excessiva.

---

## 7. Máquina de Estados dos Ativos no Sistema

Todo ativo monitorado deve transitar exclusivamente entre os seguintes 4 estados:

1. **`APROVADO_APORTE`:** Passou na Camada 1 + Passou na Camada 2 + Revisão Trimestral em dia (`RN-26`) + $P_{atual} \le P_{teto}$. *(Elegível para receber dinheiro novo).*
2. **`AGUARDAR_PRECO`:** Passou em todos os fundamentos e revisões, mas $P_{atual} > P_{teto}$. *(Mantém em carteira, recebe dividendos, não compra).*
3. **`BLOQUEADO_REVISAO`:** Fundamentos numéricos ok, mas `data_ultima_auditoria_manual` $> 100$ dias. *(Pausa aportes até o usuário auditar o último balanço).*
4. **`QUARENTENA_REVISAO`:** Violou qualquer Gatilho Vermelho setorial (`RN-17`, `RN-19`, `RN-21`, `RN-23` ou `RN-25`). *(Alerta crítico de saída/venda).*