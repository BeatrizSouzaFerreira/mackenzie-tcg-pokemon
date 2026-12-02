# Histórico de Prompts (Formato CREATE)

## Prompt 1 — Definição de Persona, Especificação e Arquitetura SDD
- **Character (Personagem):** Engenheiro de Dados Sênior especialista em arquitetura Medallion, DuckDB e Spec-Driven Development.
- **Request (Pedido):** Estruturar persona, objetivos de negócio, especificação verificável, ADRs e plano de tarefas para o projeto "Cartas Pokémon como Ativo de Coleção" usando a coleção `SV09: Journey Together` (`group_id=24073`).
- **Examples (Exemplos):** Contrato Silver da turma (`colecao`, `produto`, `preco_diario`, `cambio_diario`, `cdi_diario`) e esquema estrela Gold (`fato_preco_diario`, `fato_cambio_diario`, dimensões).
- **Adjustments (Ajustes):** Não usar AWS; usar RustFS compatível com S3 em modo path-style; manter credenciais apenas em `.env` e GitHub Secrets; registrar ADR da carteira própria antes do primeiro cálculo.
- **Type of Output (Tipo de Saída):** Documentos Markdown em `AGENTS.md`, `specs/` e `docs/adrs/`.
- **Extras:** Incluir matriz de rastreabilidade e validação ATAM destacando a sensibilidade da taxa de venda de 15%.

## Prompt 2 — Coletor Diário Idempotente e Camada Silver
- **Character:** Engenheiro de Dados Python com foco em ingestão confiável e qualidade de dados.
- **Request:** Implementar o coletor diário consumindo TCGCSV, PTAX OData BCB e CDI SGS 12 gravando JSON bruto imutável no RustFS, seguido da transformação Silver com Pydantic e quarentena, além de workflow diário no GitHub Actions.
- **Examples:** Chaves particionadas `raw/tcgplayer/group_id=24073/data=YYYY-MM-DD/products.json` e `silver/preco_diario/group_id=24073/data=YYYY-MM-DD/preco.parquet`.
- **Adjustments:** `User-Agent` próprio e pausa >= 100 ms no TCGCSV; tratar `Fechamento PTAX` no boletim do BCB; preservar `NULL` em `market_price` ausente.
- **Type of Output:** Módulos Python em `src/` e workflow `.github/workflows/coleta_diaria.yml`.
- **Extras:** Garantir idempotência com `head_object` para que execuções repetidas no mesmo dia façam `[SKIP]`.

## Prompt 3 — Camada Gold (DuckDB + httpfs), Carteira R$ 1.000 e Dashboard
- **Character:** Analytics Engineer especialista em DuckDB, modelagem dimensional e Streamlit.
- **Request:** Construir a camada Gold lendo a Silver de toda a turma com `httpfs`, aplicando `ASOF JOIN` para PTAX, simulando as 5 carteiras de R$ 1.000 (`selado`, `cesta_raras`, `propria`, `dolar`, `cdi`), publicando em `gold_turma/carteira/` e criando o dashboard em Streamlit respondendo às 5 perguntas em reais e dólar.
- **Examples:** Decomposição `(1 + r_brl) = (1 + r_usd) * (1 + r_cambio)`; exclusão de `Code Card` nas perguntas 1, 3 e 4; filtros de preço mínimo em USD.
- **Adjustments:** Tolerância a arquivos de colegas fora de padrão via `union_by_name=true` e fallback seguro; exibir imagens e links do TCGplayer; comparar taxa de venda 15% vs 0%.
- **Type of Output:** `src/gold.py`, `src/rebuild.py`, `app.py` e suíte `pytest` em `tests/`.
- **Extras:** Testes unitários específicos para `ASOF JOIN` no feriado de `09/10` a `13/10` e garantia de ausência de vazamento de futuro na composição da carteira.