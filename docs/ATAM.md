# Validação Arquitetural (ATAM)

## Cenários de Atributos de Qualidade

| Atributo | Cenário | Decisão Arquitetural | Risco / Ponto de Sensibilidade |
| --- | --- | --- | --- |
| **Integridade / Confiabilidade** | Coleta rodar mais de uma vez no mesmo dia ou falhar por oscilação de rede | Checagem `head_object` antes de gravar em `raw/` (idempotência) + agendamento no GitHub Actions com `workflow_dispatch` manual | Lacunas em dias sem execução ficam registradas no README; nunca preencher com dado inventado |
| **Interoperabilidade** | Gold precisa ler arquivos Parquet gerados por toda a turma no RustFS | Contrato Silver validado com Pydantic + leitura DuckDB com `union_by_name=true` e fallback por arquivo | Um arquivo fora de contrato de outro aluno poderia quebrar a leitura coletiva; mitigado pelo isolamento por arquivo com log de aviso |
| **Auditabilidade Financeira** | Preço em fim de semana ou feriado sem PTAX do BCB | `ASOF JOIN` (`p.data >= c.data`) persistindo `data_ptax` e `cotacao_venda` em `fato_preco_diario` | Usar `LEFT JOIN` geraria nulos; usar cotação futura criaria viés de antecipação (look-ahead bias) |
| **Sensibilidade Econômica (Trade-off)** | Impacto da taxa de venda de 15% no resultado do desafio da carteira de R$ 1.000 | Parâmetro `taxa_venda` configurável (0,15 padrão e 0,00 para comparação no painel) | Em horizontes curtos (semanas), o custo de saída de 15% penaliza fortemente cartas e selados frente ao CDI e ao dólar — este é o principal **ponto de sensibilidade** do negócio |
| **Segurança** | Repositório público no GitHub | Credenciais exclusivamente em `.env` (ignorado pelo `.gitignore`) e GitHub Actions Secrets | Exposição acidental em commits; mitigada por revisão de `git status` e varredura de segredos antes da entrega |
| **Manutenibilidade / Reprodutibilidade** | Necessidade de reprocessar toda a Silver e Gold após ajustes de regra | Pipeline determinístico acionado por um único comando (`python -m src.rebuild`) | Separação clara entre `raw/` (imutável) e camadas derivadas (`silver/`, `gold/`, `gold_turma/`) |