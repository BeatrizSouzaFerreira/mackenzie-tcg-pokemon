# Persona e Objetivos de Negócio

## Persona
- **Nome fictício:** Lucas, 31 anos, residente no Brasil.
- **Perfil:** Colecionador e investidor casual de Pokémon TCG que compra cartas avulsas e produtos selados (Booster Boxes, Elite Trainer Boxes, Booster Bundles) com objetivo de preservar e valorizar capital em reais.
- **Dores principais:**
  - Os preços de referência estão em dólar (TCGplayer), misturando variação do ativo com variação cambial (USD/BRL).
  - Falta clareza se vale mais a pena guardar caixas seladas ou comprar cartas raras avulsas.
  - Dificuldade em saber se a coleção escolhida está rendendo mais do que alternativas simples como dólar parado ou CDI.

## Objetivos de Negócio
1. Construir série histórica diária confiável e auditável de preços (TCGCSV), câmbio (PTAX BCB) e renda fixa (CDI SGS 12) para a coleção `SV09: Journey Together` (`group_id=24073`).
2. Padronizar dados na camada Silver no contrato comum da turma para permitir comparação entre coleções.
3. Responder às 5 perguntas de investimento em reais (com alternância para dólar) decompondo retorno em efeito do ativo, efeito do câmbio e efeito cruzado.
4. Simular o desafio da carteira de R$ 1.000,00 sob premissas realistas (unidades inteiras, spread PTAX compra/venda, taxa de venda de 15% e caixa rendendo CDI) e publicar no placar da turma.