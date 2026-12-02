# Cartas Pokémon como Ativo de Coleção — MBA Engenharia de Dados (Mackenzie)

Pipeline completo em arquitetura Medallion (`raw` → `silver` → `gold` / `gold_turma`) construído sob **Spec-Driven Development (SDD)** para a disciplina **Data Collection and Storage**.

## Coleção Escolhida
- **Coleção:** SV09: Journey Together
- **Sigla:** `JTG`
- **groupId:** `24073`
- **Data de lançamento:** `2025-03-28`
- **Responsável:** Beatriz de Souza Ferreira
- **Início da série coletada:** `2026-12-02` *(coleta automatizada diariamente às 21h30 UTC / 18h30 BRT via GitHub Actions; não há preenchimento de datas anteriores com dados inventados).*

## Arquitetura do Projeto
1. **Coletor (`src/coletor.py`):** coleta diária idempotente via TCGCSV (`User-Agent` próprio e pausa >= 100 ms), PTAX (OData BCB) e CDI (SGS série 12), salvando JSON imutável em `tcg/raw/`.
2. **Camada Silver (`src/silver.py` + `src/schemas.py`):** validação linha a linha com Pydantic no contrato comum da turma, preservando `NULL` em preços ausentes e direcionando falhas para `tcg/quarentena/group_id=24073/`.
3. **Camada Gold (`src/gold.py`):** esquema estrela construído no DuckDB com `httpfs` sobre a Silver de **toda a turma** (`fato_preco_diario`, `fato_cambio_diario`, `dim_produto`, `dim_colecao`, `dim_data`, `dim_acabamento`), conversão cambial sem vazamento de futuro (`ASOF JOIN` `p.data >= c.data`) e simulação do desafio da carteira de R$ 1.000,00 publicada em `tcg/gold_turma/carteira/group_id=24073/carteira.parquet`.
4. **Dashboard (`app.py`):** aplicação em Streamlit respondendo às 5 perguntas de investimento em reais (com chave para dólar), decomposição `(1 + r_brl) = (1 + r_usd) × (1 + r_cambio)`, imagens e links do TCGplayer, desafio da carteira (taxa 15% vs. 0%) e placar da turma.
5. **Documentação SDD:** `AGENTS.md`, `specs/`, `docs/adrs/`, `docs/ATAM.md`, `docs/rastreabilidade.md` e `docs/prompts.md`.

## Como Rodar do Zero

### 1. Clonar o repositório e instalar dependências
```bash
git clone [https://github.com/BeatrizSouzaFerreira/mackenzie-tcg-pokemon.git](https://github.com/BeatrizSouzaFerreira/mackenzie-tcg-pokemon.git)
cd mackenzie-tcg-pokemon
pip install -r requirements.txt