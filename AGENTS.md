# AGENTS.md — Projeto Cartas Pokémon como Ativo de Coleção

## Contexto do Projeto
- **Disciplina:** Data Collection and Storage (MBA Engenharia de Dados — Mackenzie)
- **Responsável:** Beatriz de Souza Ferreira
- **Coleção:** SV09: Journey Together (`JTG`, `group_id = 24073`, lançamento `2025-03-28`)
- **Método:** Spec-Driven Development (SDD) com prompts no formato CREATE.

## Regras Invioláveis
1. **Segredos:** nunca gravar `.env`, senhas, chaves S3 ou tokens em código, commits, logs ou documentação.
2. **Imutabilidade do Raw:** nunca sobrescrever ou apagar objetos em `raw/`. Sempre verificar existência (`head_object`) antes de gravar.
3. **Escopo de Escrita:** gravar somente nas partições da coleção `group_id=24073`. Ler as demais coleções apenas em modo leitura (`silver/` e `gold_turma/`).
4. **Contrato Comum:** respeitar estritamente nomes e tipos de colunas de `silver/` e `gold_turma/carteira/`.
5. **Nulo não é zero:** `market_price` ausente permanece `NULL` na Silver e na Gold.
6. **Sem vazamento de futuro:** PTAX usa sempre a última cotação conhecida (`ASOF JOIN` com `p.data >= c.data`) e a composição das carteiras usa apenas preços do primeiro dia de coleta.
7. **Reprodutibilidade:** Silver e Gold devem ser integralmente reconstruíveis a partir do `raw/` com um único comando (`python -m src.rebuild`).

## Comandos Principais
- Coleta diária: `python -m src.coletor`
- Reconstrução completa (Silver + Gold): `python -m src.rebuild`
- Testes automatizados: `pytest -v`
- Dashboard: `streamlit run app.py`