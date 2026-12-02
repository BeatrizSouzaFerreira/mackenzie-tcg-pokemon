# ADR-001: Modelagem Dimensional em Esquema Estrela na Camada Gold

- **Data:** 2026-12-02
- **Status:** Aceito
- **Responsável:** Beatriz de Souza Ferreira

## Contexto
O dashboard precisa responder às cinco perguntas de investimento (ranking de valorização decomposta, selado vs. cartas avulsas, comparação entre coleções da turma, concentração de valor por raridade e dispersão risco × retorno) além do desafio da carteira de R$ 1.000,00, consolidando arquivos Parquet de todos os alunos no RustFS.

## Decisão
Adotar um **esquema estrela (Star Schema)** materializado em Parquet em `gold/group_id=24073/` e consultado via **DuckDB + extensão `httpfs`**:
- **Fatos:** `fato_preco_diario` (grão: `data`, `product_id`, `group_id`, `acabamento`, contendo `market_price_brl`, `cotacao_venda`, `cotacao_compra` e `data_ptax`) e `fato_cambio_diario` (grão: dia de calendário contínuo com PTAX via `ASOF JOIN` e `taxa_cdi` zerada em dias não úteis).
- **Dimensões:** `dim_produto`, `dim_colecao`, `dim_data` e `dim_acabamento`.
- **Atributos derivados em tempo de consulta:** métricas como `dias_desde_lancamento` (`fato.data - dim_colecao.data_lancamento`) não são armazenadas em dimensões para evitar redundância e manter consistência temporal.
- **Regra cambial:** junção via `ASOF JOIN` (`p.data >= c.data`), impedindo o uso de cotações futuras em fins de semana e feriados.

## Consequências
- **Positivas:** cada uma das 5 perguntas vira uma agregação direta e auditável sobre `fato_preco_diario`; qualquer valor em reais no painel pode ser recalculado manualmente usando `market_price`, `cotacao_venda` e `data_ptax`.
- **Trade-offs:** exige varredura de múltiplos Parquets no RustFS durante o rebuild; mitigado pela leitura tolerante a falhas com `union_by_name=true` e materialização da Gold em poucos arquivos consolidados.