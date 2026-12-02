# Matriz de Rastreabilidade

| ID | Requisito | Artefatos de Código | Testes (`tests/`) | Documentação / ADR |
| --- | --- | --- | --- | --- |
| **RF-01** | Coleta diária (TCGCSV, PTAX, CDI) em `raw/` | `src/coletor.py`, `.github/workflows/coleta_diaria.yml` | `tests/test_coletor.py` | `specs/02_especificacao_e_plano.md` |
| **RF-02** | Idempotência na escrita do `raw/` | `src/coletor.py` (`save_raw_if_absent`), `src/storage.py` | `tests/test_coletor.py` | `docs/ATAM.md` |
| **RF-03** | Contrato Silver com Pydantic e `quarentena/` | `src/schemas.py`, `src/silver.py` | `tests/test_silver.py` | `specs/02_especificacao_e_plano.md` |
| **RF-04** | Gold dimensional em esquema estrela no DuckDB | `src/gold.py` | `tests/test_gold.py` | `docs/adrs/ADR-001-modelo-dimensional.md` |
| **RF-05** | Conversão BRL sem vazamento de futuro (`ASOF JOIN`) | `src/gold.py` (`build_cambio_asof`) | `tests/test_gold.py` (semana 09/10–13/10) | `docs/adrs/ADR-001-modelo-dimensional.md` |
| **RF-06** | Desafio da carteira (5 carteiras + `gold_turma`) | `src/gold.py` (`simulate_portfolios`) | `tests/test_carteira.py` (anti-futuro + CDI) | `docs/adrs/ADR-002-carteira-e-premissas.md` |
| **RF-07** | Dashboard Streamlit (5 perguntas + carteira + placar) | `app.py` | Validação visual e testes de métricas | `specs/01_persona_e_objetivos.md` |
| **RNF-01** | Ausência de segredos no repositório | `.gitignore`, `.env.example`, `src/config.py` | Varredura de segredos | `AGENTS.md`, `docs/ATAM.md` |
| **RNF-02** | Reconstrução Silver + Gold com comando único | `src/rebuild.py` | Execução ponta a ponta | `README.md` |