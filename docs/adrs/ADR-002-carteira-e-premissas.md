# ADR-002: Regras de Montagem da Carteira Própria, Fallback de Selado e Taxa de Venda

- **Data:** 2026-12-02 (registrado antes da primeira execução do cálculo da carteira)
- **Status:** Aceito
- **Responsável:** Beatriz de Souza Ferreira

## Contexto
O desafio da carteira simula o investimento de R$ 1.000,00 no primeiro dia de coleta da coleção `SV09: Journey Together` (`group_id=24073`) em cinco estratégias (`selado`, `cesta_raras`, `propria`, `dolar`, `cdi`). A definição da carteira `propria`, o critério do selado e a hipótese de taxa de venda precisam ser registrados formalmente antes do primeiro cálculo.

## Decisões
1. **Taxa de venda do marketplace:** adotar **15% (`0.15`)** como hipótese padrão de custos de venda (comissão do TCGplayer + processamento de pagamento + envio). O dashboard exibe ambos os cenários (`15%` e `0%`) para análise de sensibilidade no ATAM.
2. **Regra de seleção da carteira `selado`:** buscar produtos com `tipo_produto = 'selado'` cujo nome contenha `"Booster Box"` (priorizando `"Booster Box"` padrão, excluindo `"Case"` de 6 caixas) e que tenham `market_price` válido e preço em BRL <= R$ 1.000,00 no dia 1. Caso não exista Booster Box elegível com preço no dia 1, selecionar o produto `selado` de maior `market_price` disponível com preço no dia 1 que permita ao menos 1 unidade inteira (ou, se nenhum couber em R$ 1.000, o selado de maior preço com 0 unidades e 100% em caixa).
3. **Regra da carteira `propria` (Estratégia Híbrida Balanceada 50/50):**
   - **Objetivo:** combinar a estabilidade histórica de produtos selados com o potencial de valorização de cartas raras acessíveis, evitando que o orçamento fique travado em caixa por cartas acima de R$ 100,00.
   - **Parcela 1 (até R$ 500,00 em Selado):** comprar unidades inteiras do produto `selado` mais caro da coleção `24073` no dia 1 cujo preço unitário em reais (`market_price * PTAX_venda`) seja `<= R$ 500,00` (ex.: Elite Trainer Box ou Booster Bundle).
   - **Parcela 2 (até R$ 500,00 em Cartas Mid-Tier):** selecionar as **5 cartas avulsas** (`tipo_produto = 'carta'`, excluindo `Code Card`) de maior `market_price` no dia 1 cujo preço unitário em reais esteja entre **R$ 20,00 e R$ 100,00**, alocando até R$ 100,00 em unidades inteiras de cada uma.
   - **Caixa:** toda sobra não alocada em unidades inteiras permanece em caixa rendendo CDI nos dias úteis seguintes.
4. **Avaliação diária e preço ausente:** liquidação diária calculada com `unidades * market_price * (1 - taxa_venda) * PTAX_compra + caixa_cdi`. Em dias sem `market_price`, aplica-se o último preço observado (forward-fill exclusivo na simulação, sem alterar a Silver) sinalizando `usou_preco_carregado = True`.

## Consequências
- **Positivas:** estratégia transparente, 100% determinística a partir do dia 1 (sem vazamento de dados futuros) e capaz de alocar efetivamente a maior parte dos R$ 1.000,00 mesmo em coleções com cartas de topo acima de R$ 100,00.
- **Trade-offs:** limita a exposição às cartas mais caras ("chase cards" acima de R$ 100), o que será contrastado diretamente com `cesta_raras` e `selado` no dashboard.