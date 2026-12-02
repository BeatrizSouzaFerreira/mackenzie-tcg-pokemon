# Especificação, Plano de Arquitetura e Tarefas

## Requisitos Funcionais (RF)
- **RF-01 (Coleta Diária):** Coletar 1x/dia produtos e preços da coleção `24073` no TCGCSV (com `User-Agent` próprio e pausa >= 100 ms), PTAX (OData BCB) e CDI (SGS série 12), salvando o JSON original em `raw/`.
- **RF-02 (Idempotência do Raw):** Checar existência da chave antes de gravar; execuções repetidas no mesmo dia não sobrescrevem nem duplicam objetos.
- **RF-03 (Camada Silver + Quarentena):** Validar registros com Pydantic no contrato comum da turma, preservando `NULL` em preços ausentes e enviando registros inválidos para `quarentena/`.
- **RF-04 (Camada Gold Dimensional):** Construir esquema estrela via DuckDB + `httpfs` lendo a Silver de todas as coleções da turma (`fato_preco_diario`, `fato_cambio_diario`, `dim_produto`, `dim_colecao`, `dim_data`, `dim_acabamento`).
- **RF-05 (Conversão Cambial sem Futuro):** Aplicar `ASOF JOIN` (`p.data >= c.data`) para usar a PTAX de fechamento do dia ou do dia útil anterior mais próximo.
- **RF-06 (Desafio da Carteira R$ 1.000):** Simular as 5 carteiras (`selado`, `cesta_raras`, `propria`, `dolar`, `cdi`) com unidades inteiras, sobra rendendo CDI em dias úteis, avaliação por valor de liquidação (PTAX compra e taxa de venda de 15%) e gravação em `gold_turma/carteira/group_id=24073/carteira.parquet`.
- **RF-07 (Dashboard):** Exibir as 5 perguntas de investimento em reais (com chave para dólar), imagens das cartas, links do TCGplayer e o desafio da carteira (com e sem taxa de venda) + placar da turma.

## Requisitos Não Funcionais (RNF)
- **RNF-01 (Segurança):** Zero credenciais no repositório Git (uso exclusivo de `.env` local ignorado e GitHub Secrets).
- **RNF-02 (Reconstrução Única):** Comando único `python -m src.rebuild` recria Silver e Gold integralmente a partir do `raw/`.
- **RNF-03 (Qualidade e Testes):** Suíte `pytest` cobrindo contrato Pydantic, quarentena, idempotência com dublês de teste, `ASOF JOIN` em fim de semana/feriado (`09/10` a `13/10`) e ausência de vazamento de futuro na carteira.

## Arquitetura Medallion
`APIs (TCGCSV + BCB)` -> `GitHub Actions (cron diário 21h30 UTC)` -> `RustFS raw/ (JSON imutável)` -> `Python + Pydantic -> RustFS silver/ (Parquet contrato turma)` -> `DuckDB + httpfs -> RustFS gold/ e gold_turma/` -> `Streamlit Dashboard`.

## Plano de Tarefas
1. [x] Reservar coleção `24073` e configurar repositório público + ambiente Python.
2. [x] Implementar `src/coletor.py` e agendar via `.github/workflows/coleta_diaria.yml`.
3. [x] Implementar contratos Pydantic (`src/schemas.py`) e geração da Silver (`src/silver.py`).
4. [x] Registrar artefatos SDD e ADRs (incluindo regra da carteira `propria` antes do primeiro cálculo).
5. [ ] Implementar Camada Gold dimensional + simulador das 5 carteiras (`src/gold.py`) e comando `src/rebuild.py`.
6. [ ] Implementar Dashboard em Streamlit (`app.py`).
7. [ ] Implementar testes automatizados em `tests/` e fechar ATAM + rastreabilidade + auditoria de segredos.