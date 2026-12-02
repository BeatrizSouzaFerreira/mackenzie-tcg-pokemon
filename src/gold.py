import io
import logging
from datetime import date
from typing import Any

import duckdb
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from src.config import Settings, load_settings
from src.storage import LakeStorage

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)

TAXA_VENDA_PADRAO = 0.15
CAPITAL_INICIAL_BRL = 1000.0

SCHEMA_GOLD_TURMA_CARTEIRA = pa.schema(
    [
        ("data", pa.date32()),
        ("group_id", pa.int32()),
        ("carteira", pa.string()),
        ("valor_brl", pa.float64()),
        ("retorno_acumulado", pa.float64()),
        ("taxa_venda", pa.float64()),
    ]
)


def create_duckdb_s3_connection(settings: Settings) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(database=":memory:")
    con.execute("INSTALL httpfs;")
    con.execute("LOAD httpfs;")

    endpoint_clean = (
        settings.s3_endpoint.replace("https://", "")
        .replace("http://", "")
        .rstrip("/")
    )
    use_ssl = "true" if settings.s3_endpoint.startswith("https://") else "false"

    con.execute(
        f"""
        CREATE OR REPLACE SECRET rustfs (
            TYPE S3,
            KEY_ID '{settings.s3_access_key}',
            SECRET '{settings.s3_secret_key}',
            REGION '{settings.s3_region}',
            ENDPOINT '{endpoint_clean}',
            URL_STYLE 'path',
            USE_SSL {use_ssl}
        );
        """
    )
    return con


def upload_arrow_parquet(
    storage: LakeStorage,
    key: str,
    table: pa.Table,
) -> None:
    buf = io.BytesIO()
    pq.write_table(table, buf)
    storage.upload_bytes(key, buf.getvalue(), content_type="application/octet-stream")
    logger.info("[OK] Gravado em Gold: %s (%d linhas)", key, table.num_rows)


def read_silver_parquets_resilient(
    con: duckdb.DuckDBPyConnection,
    storage: LakeStorage,
    prefix: str,
    view_name: str,
    select_expr: str,
) -> int:
    keys = [k for k in storage.list_keys(prefix) if k.endswith(".parquet")]
    if not keys:
        raise RuntimeError(f"Nenhum arquivo Parquet encontrado em {prefix}")

    urls = [f"s3://{storage.bucket}/{k}" for k in keys]
    urls_sql = ", ".join(f"'{u}'" for u in urls)

    try:
        con.execute(
            f"""
            CREATE OR REPLACE TEMP VIEW {view_name} AS
            SELECT {select_expr}
            FROM read_parquet([{urls_sql}], union_by_name=true, hive_partitioning=false)
            """
        )
        count = con.execute(f"SELECT COUNT(*) FROM {view_name}").fetchone()[0]
        logger.info("Lido %s via httpfs: %d arquivos, %d linhas", view_name, len(urls), count)
        return count
    except Exception as exc:
        logger.warning(
            "Leitura em lote de %s falhou (%s). Tentando leitura tolerante por arquivo...",
            view_name,
            exc,
        )

    valid_tables: list[pa.Table] = []
    for u in urls:
        try:
            tbl = con.execute(
                f"SELECT {select_expr} FROM read_parquet('{u}', hive_partitioning=false)"
            ).to_arrow_table()
            if tbl.num_rows > 0:
                valid_tables.append(tbl)
        except Exception as file_exc:
            logger.warning("Ignorando arquivo fora do contrato (%s): %s", u, file_exc)

    if not valid_tables:
        raise RuntimeError(f"Nenhum arquivo válido encontrado em {prefix}")

    combined = pa.concat_tables(valid_tables, promote_options="default")
    con.register(f"_raw_{view_name}", combined)
    con.execute(f"CREATE OR REPLACE TEMP VIEW {view_name} AS SELECT * FROM _raw_{view_name}")
    logger.info(
        "Lido %s (modo tolerante): %d/%d arquivos válidos, %d linhas",
        view_name,
        len(valid_tables),
        len(urls),
        combined.num_rows,
    )
    return combined.num_rows


def build_cambio_asof_df(
    precos_df: pd.DataFrame,
    cambio_df: pd.DataFrame,
) -> pd.DataFrame:
    """Função pura usando DuckDB ASOF JOIN (p.data >= c.data) — facilita testes unitários."""
    con = duckdb.connect(database=":memory:")
    con.register("precos_in", precos_df)
    con.register("cambio_in", cambio_df)

    query = """
        WITH cambio_ordenado AS (
            SELECT
                CAST(data AS DATE) AS data,
                CAST(cotacao_compra AS DOUBLE) AS cotacao_compra,
                CAST(cotacao_venda AS DOUBLE) AS cotacao_venda
            FROM cambio_in
            ORDER BY data
        ),
        precos_ordenados AS (
            SELECT *
            FROM precos_in
            ORDER BY CAST(data AS DATE)
        )
        SELECT
            CAST(p.data AS DATE) AS data,
            p.product_id,
            p.group_id,
            p.acabamento,
            CAST(p.market_price AS DOUBLE) AS market_price,
            CAST(p.low_price AS DOUBLE) AS low_price,
            CAST(p.mid_price AS DOUBLE) AS mid_price,
            CAST(p.high_price AS DOUBLE) AS high_price,
            p.moeda,
            c.data AS data_ptax,
            c.cotacao_compra,
            c.cotacao_venda,
            CASE
                WHEN p.market_price IS NULL THEN NULL
                ELSE CAST(p.market_price AS DOUBLE) * c.cotacao_venda
            END AS market_price_brl
        FROM precos_ordenados p
        ASOF JOIN cambio_ordenado c
          ON CAST(p.data AS DATE) >= c.data
    """
    return con.execute(query).df()


def _select_best_selado(
    dia1: pd.DataFrame,
    max_budget_brl: float,
    prefer_booster_box: bool,
) -> pd.Series | None:
    selados = dia1[
        (dia1["tipo_produto"] == "selado")
        & (dia1["market_price"].notna())
        & (dia1["market_price"] > 0)
    ].copy()
    if selados.empty:
        return None

    selados["preco_brl"] = selados["market_price"] * selados["cotacao_venda"]

    if prefer_booster_box:
        boxes = selados[
            selados["nome"].str.contains("booster box", case=False, na=False)
            & ~selados["nome"].str.contains("case", case=False, na=False)
        ]
        elegiveis_box = boxes[boxes["preco_brl"] <= max_budget_brl]
        if not elegiveis_box.empty:
            return elegiveis_box.sort_values("market_price", ascending=False).iloc[0]

    elegiveis = selados[selados["preco_brl"] <= max_budget_brl]
    if not elegiveis.empty:
        return elegiveis.sort_values("market_price", ascending=False).iloc[0]

    return selados.sort_values("market_price", ascending=False).iloc[0]


def simulate_portfolios(
    fato_preco_colecao: pd.DataFrame,
    dim_produto_colecao: pd.DataFrame,
    fato_cambio: pd.DataFrame,
    group_id: int,
    taxa_venda: float = TAXA_VENDA_PADRAO,
    capital_inicial: float = CAPITAL_INICIAL_BRL,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Simula as 5 carteiras (selado, cesta_raras, propria, dolar, cdi) usando apenas
    preços do primeiro dia para montar as posições (zero vazamento de futuro).
    Retorna:
      - df_diario: evolução diária de cada carteira
      - df_composicao: itens comprados no dia 1 em cada carteira
    """
    if fato_preco_colecao.empty or fato_cambio.empty:
        raise RuntimeError("Dados insuficientes para simular carteiras.")

    precos = fato_preco_colecao.copy()
    precos["data"] = pd.to_datetime(precos["data"]).dt.date

    cambio = fato_cambio.copy()
    cambio["data"] = pd.to_datetime(cambio["data"]).dt.date
    cambio = cambio.sort_values("data").drop_duplicates("data")

    prods = dim_produto_colecao[
        ["product_id", "nome", "tipo_produto", "raridade", "image_url", "url"]
    ].drop_duplicates("product_id")

    # Data 1 = primeiro dia com coleta da coleção
    dia_inicio: date = min(precos["data"])
    dia_fim: date = max(precos["data"])

    calendario = cambio[
        (cambio["data"] >= dia_inicio) & (cambio["data"] <= dia_fim)
    ].sort_values("data").reset_index(drop=True)

    if calendario.empty:
        raise RuntimeError("Calendário de câmbio vazio para o período da coleção.")

    ptax_venda_d1 = float(calendario.iloc[0]["cotacao_venda"])

    # Base do dia 1 para montagem (sem usar absolutamente nada de datas > dia_inicio)
    dia1 = precos[precos["data"] == dia_inicio].merge(prods, on="product_id", how="left")
    dia1 = dia1.sort_values(
        ["product_id", "market_price"], ascending=[True, False]
    ).drop_duplicates(["product_id", "acabamento"])

    # --- 1) Carteira SELADO ---
    pos_selado: list[dict[str, Any]] = []
    caixa_selado = capital_inicial
    best_selado = _select_best_selado(dia1, max_budget_brl=capital_inicial, prefer_booster_box=True)
    if best_selado is not None:
        preco_unit_brl = float(best_selado["market_price"]) * ptax_venda_d1
        qtd = int(capital_inicial // preco_unit_brl) if preco_unit_brl > 0 else 0
        if qtd > 0:
            custo = qtd * preco_unit_brl
            caixa_selado -= custo
            pos_selado.append(
                {
                    "carteira": "selado",
                    "product_id": int(best_selado["product_id"]),
                    "acabamento": str(best_selado["acabamento"]),
                    "nome": str(best_selado["nome"]),
                    "tipo_produto": "selado",
                    "unidades": qtd,
                    "preco_compra_usd": float(best_selado["market_price"]),
                    "custo_total_brl": custo,
                }
            )

    # --- 2) Carteira CESTA_RARAS (R$ 100 em cada uma das 10 cartas mais caras no dia 1) ---
    pos_raras: list[dict[str, Any]] = []
    caixa_raras = capital_inicial
    cartas_d1 = dia1[
        (dia1["tipo_produto"] == "carta")
        & (dia1["raridade"].fillna("").str.lower() != "code card")
        & (dia1["market_price"].notna())
        & (dia1["market_price"] > 0)
    ].copy()
    # Um registro (o acabamento mais caro) por carta para escolher as top 10
    top10_cartas = (
        cartas_d1.sort_values("market_price", ascending=False)
        .drop_duplicates("product_id")
        .head(10)
    )
    for _, row in top10_cartas.iterrows():
        preco_unit_brl = float(row["market_price"]) * ptax_venda_d1
        qtd = int(100.0 // preco_unit_brl) if preco_unit_brl > 0 else 0
        if qtd > 0:
            custo = qtd * preco_unit_brl
            caixa_raras -= custo
            pos_raras.append(
                {
                    "carteira": "cesta_raras",
                    "product_id": int(row["product_id"]),
                    "acabamento": str(row["acabamento"]),
                    "nome": str(row["nome"]),
                    "tipo_produto": "carta",
                    "unidades": qtd,
                    "preco_compra_usd": float(row["market_price"]),
                    "custo_total_brl": custo,
                }
            )

    # --- 3) Carteira PROPRIA (ADR-002: até R$ 500 selado + 5 cartas mid-tier R$ 20..R$ 100) ---
    pos_propria: list[dict[str, Any]] = []
    caixa_propria = capital_inicial
    selado_prop = _select_best_selado(dia1, max_budget_brl=500.0, prefer_booster_box=False)
    if selado_prop is not None:
        preco_unit_brl = float(selado_prop["market_price"]) * ptax_venda_d1
        qtd = int(500.0 // preco_unit_brl) if preco_unit_brl > 0 else 0
        if qtd > 0:
            custo = qtd * preco_unit_brl
            caixa_propria -= custo
            pos_propria.append(
                {
                    "carteira": "propria",
                    "product_id": int(selado_prop["product_id"]),
                    "acabamento": str(selado_prop["acabamento"]),
                    "nome": str(selado_prop["nome"]),
                    "tipo_produto": "selado",
                    "unidades": qtd,
                    "preco_compra_usd": float(selado_prop["market_price"]),
                    "custo_total_brl": custo,
                }
            )

    cartas_mid = cartas_d1.copy()
    cartas_mid["preco_brl"] = cartas_mid["market_price"] * ptax_venda_d1
    top5_mid = (
        cartas_mid[(cartas_mid["preco_brl"] >= 20.0) & (cartas_mid["preco_brl"] <= 100.0)]
        .sort_values("market_price", ascending=False)
        .drop_duplicates("product_id")
        .head(5)
    )
    if top5_mid.empty:
        # Fallback seguro caso não haja cartas nessa faixa exata
        top5_mid = (
            cartas_mid[cartas_mid["preco_brl"] <= 100.0]
            .sort_values("market_price", ascending=False)
            .drop_duplicates("product_id")
            .head(5)
        )

    for _, row in top5_mid.iterrows():
        preco_unit_brl = float(row["market_price"]) * ptax_venda_d1
        qtd = int(100.0 // preco_unit_brl) if preco_unit_brl > 0 else 0
        if qtd > 0 and qtd * preco_unit_brl <= caixa_propria:
            custo = qtd * preco_unit_brl
            caixa_propria -= custo
            pos_propria.append(
                {
                    "carteira": "propria",
                    "product_id": int(row["product_id"]),
                    "acabamento": str(row["acabamento"]),
                    "nome": str(row["nome"]),
                    "tipo_produto": "carta",
                    "unidades": qtd,
                    "preco_compra_usd": float(row["market_price"]),
                    "custo_total_brl": custo,
                }
            )

    # Mapa rápido de preços observados: (data, product_id, acabamento) -> market_price
    price_lookup: dict[tuple[date, int, str], float] = {}
    for _, r in precos.iterrows():
        if pd.notna(r["market_price"]):
            price_lookup[(r["data"], int(r["product_id"]), str(r["acabamento"]))] = float(
                r["market_price"]
            )

    # Estado inicial de cada carteira
    usd_dolar = capital_inicial / ptax_venda_d1
    saldo_cdi = capital_inicial
    caixas = {
        "selado": caixa_selado,
        "cesta_raras": caixa_raras,
        "propria": caixa_propria,
    }
    posicoes = {
        "selado": pos_selado,
        "cesta_raras": pos_raras,
        "propria": pos_propria,
    }
    ultimo_preco_item: dict[tuple[str, int, str], float] = {}
    for nome_cart, itens in posicoes.items():
        for it in itens:
            ultimo_preco_item[(nome_cart, it["product_id"], it["acabamento"])] = it[
                "preco_compra_usd"
            ]

    registros_diarios: list[dict[str, Any]] = []

    for idx, day_row in calendario.iterrows():
        d: date = day_row["data"]
        ptax_compra = float(day_row["cotacao_compra"])
        taxa_cdi_pct = float(day_row["taxa_cdi"]) if pd.notna(day_row["taxa_cdi"]) else 0.0

        # CDI só incide a partir do 2º dia e apenas em dias úteis (taxa_cdi > 0)
        if idx > 0 and taxa_cdi_pct > 0:
            fator_cdi = 1.0 + (taxa_cdi_pct / 100.0)
            saldo_cdi *= fator_cdi
            for k in caixas:
                caixas[k] *= fator_cdi

        # 1) Carteiras de ativos físicos (selado, cesta_raras, propria)
        for nome_cart, itens in posicoes.items():
            valor_ativos_usd = 0.0
            usou_carregado = False
            for it in itens:
                chave_dia = (d, it["product_id"], it["acabamento"])
                chave_mem = (nome_cart, it["product_id"], it["acabamento"])
                if chave_dia in price_lookup:
                    preco_atual = price_lookup[chave_dia]
                    ultimo_preco_item[chave_mem] = preco_atual
                else:
                    preco_atual = ultimo_preco_item[chave_mem]
                    usou_carregado = True
                valor_ativos_usd += it["unidades"] * preco_atual

            valor_liquidacao = (
                valor_ativos_usd * (1.0 - taxa_venda) * ptax_compra + caixas[nome_cart]
            )
            registros_diarios.append(
                {
                    "data": d,
                    "group_id": group_id,
                    "carteira": nome_cart,
                    "valor_brl": round(valor_liquidacao, 4),
                    "retorno_acumulado": round((valor_liquidacao / capital_inicial) - 1.0, 6),
                    "taxa_venda": taxa_venda,
                    "usou_preco_carregado": usou_carregado,
                }
            )

        # 2) Carteira DOLAR (comprado na PTAX venda do dia 1, liquidado na PTAX compra do dia)
        valor_dolar = usd_dolar * ptax_compra
        registros_diarios.append(
            {
                "data": d,
                "group_id": group_id,
                "carteira": "dolar",
                "valor_brl": round(valor_dolar, 4),
                "retorno_acumulado": round((valor_dolar / capital_inicial) - 1.0, 6),
                "taxa_venda": 0.0,
                "usou_preco_carregado": False,
            }
        )

        # 3) Carteira CDI
        registros_diarios.append(
            {
                "data": d,
                "group_id": group_id,
                "carteira": "cdi",
                "valor_brl": round(saldo_cdi, 4),
                "retorno_acumulado": round((saldo_cdi / capital_inicial) - 1.0, 6),
                "taxa_venda": 0.0,
                "usou_preco_carregado": False,
            }
        )

    df_diario = pd.DataFrame(registros_diarios)
    todas_pos = pos_selado + pos_raras + pos_propria
    df_composicao = pd.DataFrame(todas_pos)
    return df_diario, df_composicao


def rebuild_gold(settings: Settings, storage: LakeStorage) -> None:
    gid = settings.group_id
    con = create_duckdb_s3_connection(settings)

    # 1. Ler Silver de toda a turma via DuckDB httpfs
    read_silver_parquets_resilient(
        con,
        storage,
        "silver/colecao/",
        "silver_colecao",
        """
        CAST(group_id AS INTEGER) AS group_id,
        CAST(nome AS VARCHAR) AS nome,
        CAST(sigla AS VARCHAR) AS sigla,
        CAST(data_lancamento AS DATE) AS data_lancamento,
        CAST(responsavel AS VARCHAR) AS responsavel
        """,
    )
    read_silver_parquets_resilient(
        con,
        storage,
        "silver/produto/",
        "silver_produto",
        """
        CAST(product_id AS INTEGER) AS product_id,
        CAST(group_id AS INTEGER) AS group_id,
        CAST(nome AS VARCHAR) AS nome,
        CAST(tipo_produto AS VARCHAR) AS tipo_produto,
        CAST(raridade AS VARCHAR) AS raridade,
        CAST(numero AS VARCHAR) AS numero,
        CAST(image_url AS VARCHAR) AS image_url,
        CAST(url AS VARCHAR) AS url
        """,
    )
    read_silver_parquets_resilient(
        con,
        storage,
        "silver/preco_diario/",
        "silver_preco_diario",
        """
        CAST(data AS DATE) AS data,
        CAST(product_id AS INTEGER) AS product_id,
        CAST(group_id AS INTEGER) AS group_id,
        CAST(acabamento AS VARCHAR) AS acabamento,
        CAST(market_price AS DOUBLE) AS market_price,
        CAST(low_price AS DOUBLE) AS low_price,
        CAST(mid_price AS DOUBLE) AS mid_price,
        CAST(high_price AS DOUBLE) AS high_price,
        CAST(moeda AS VARCHAR) AS moeda,
        CAST(fonte AS VARCHAR) AS fonte
        """,
    )
    read_silver_parquets_resilient(
        con,
        storage,
        "silver/cambio_diario/",
        "silver_cambio_diario",
        """
        CAST(data AS DATE) AS data,
        CAST(cotacao_compra AS DOUBLE) AS cotacao_compra,
        CAST(cotacao_venda AS DOUBLE) AS cotacao_venda,
        CAST(data_hora_cotacao AS TIMESTAMP) AS data_hora_cotacao,
        CAST(boletim AS VARCHAR) AS boletim
        """,
    )
    read_silver_parquets_resilient(
        con,
        storage,
        "silver/cdi_diario/",
        "silver_cdi_diario",
        """
        CAST(data AS DATE) AS data,
        CAST(taxa_dia AS DOUBLE) AS taxa_dia
        """,
    )

    # 2. Construir Dimensões
    dim_colecao = con.execute(
        """
        WITH base AS (
            SELECT
                group_id,
                ANY_VALUE(nome) AS nome,
                ANY_VALUE(sigla) AS sigla,
                MIN(data_lancamento) AS data_lancamento,
                ANY_VALUE(responsavel) AS responsavel
            FROM silver_colecao
            GROUP BY group_id
        )
        SELECT
            group_id,
            nome,
            sigla,
            CASE
                WHEN UPPER(nome) LIKE 'ME%' OR UPPER(sigla) IN ('MEG','PFL','ASC','POR','CRI','PBL','30C')
                    THEN 'Mega Evolution'
                ELSE 'Scarlet & Violet'
            END AS serie,
            data_lancamento,
            responsavel
        FROM base
        ORDER BY group_id
        """
    ).to_arrow_table()

    dim_produto = con.execute(
        """
        WITH dedup AS (
            SELECT
                product_id,
                group_id,
                ANY_VALUE(nome) AS nome,
                ANY_VALUE(LOWER(tipo_produto)) AS tipo_produto,
                ANY_VALUE(raridade) AS raridade,
                ANY_VALUE(numero) AS numero,
                ANY_VALUE(image_url) AS image_url,
                ANY_VALUE(url) AS url
            FROM silver_produto
            GROUP BY product_id, group_id
        )
        SELECT
            product_id,
            group_id,
            nome,
            tipo_produto,
            CASE
                WHEN tipo_produto <> 'selado' THEN NULL
                WHEN LOWER(nome) LIKE '%booster box%' THEN 'Booster Box'
                WHEN LOWER(nome) LIKE '%elite trainer box%' THEN 'Elite Trainer Box'
                WHEN LOWER(nome) LIKE '%booster bundle%' THEN 'Booster Bundle'
                WHEN LOWER(nome) LIKE '%blister%' THEN 'Blister'
                WHEN LOWER(nome) LIKE '%tin%' THEN 'Tin'
                WHEN LOWER(nome) LIKE '%booster pack%' THEN 'Booster Pack'
                ELSE 'Outro Selado'
            END AS categoria_selado,
            raridade,
            numero,
            image_url,
            url
        FROM dedup
        ORDER BY group_id, product_id
        """
    ).to_arrow_table()

    dim_acabamento = con.execute(
        """
        SELECT DISTINCT
            ROW_NUMBER() OVER (ORDER BY acabamento) AS id_acabamento,
            acabamento
        FROM (SELECT DISTINCT acabamento FROM silver_preco_diario WHERE acabamento IS NOT NULL)
        ORDER BY id_acabamento
        """
    ).to_arrow_table()

    # 3. Construir Fato Câmbio Diário (calendário contínuo + ASOF JOIN PTAX + CDI 0 em dia não útil)
    con.execute(
        """
        CREATE OR REPLACE TEMP TABLE _cambio_dedup AS
        SELECT
            data,
            AVG(cotacao_compra) AS cotacao_compra,
            AVG(cotacao_venda) AS cotacao_venda
        FROM silver_cambio_diario
        WHERE cotacao_compra IS NOT NULL AND cotacao_venda IS NOT NULL
        GROUP BY data
        ORDER BY data;

        CREATE OR REPLACE TEMP TABLE _cdi_dedup AS
        SELECT
            data,
            AVG(taxa_dia) AS taxa_dia
        FROM silver_cdi_diario
        WHERE taxa_dia IS NOT NULL
        GROUP BY data
        ORDER BY data;

        CREATE OR REPLACE TEMP TABLE _datas_bounds AS
        SELECT
            LEAST(
                (SELECT MIN(data) FROM silver_preco_diario),
                (SELECT MIN(data) FROM _cambio_dedup)
            ) AS dt_min,
            GREATEST(
                (SELECT MAX(data) FROM silver_preco_diario),
                (SELECT MAX(data) FROM _cambio_dedup)
            ) AS dt_max;

        CREATE OR REPLACE TEMP TABLE _calendario AS
        SELECT CAST(gs AS DATE) AS data
        FROM generate_series((SELECT dt_min FROM _datas_bounds), (SELECT dt_max FROM _datas_bounds), INTERVAL 1 DAY) AS t(gs)
        ORDER BY data;

        CREATE OR REPLACE TEMP TABLE _fato_cambio_diario AS
        SELECT
            cal.data,
            c.data AS data_ptax,
            c.cotacao_compra,
            c.cotacao_venda,
            COALESCE(cdi.taxa_dia, 0.0) AS taxa_cdi
        FROM _calendario cal
        ASOF JOIN _cambio_dedup c
          ON cal.data >= c.data
        LEFT JOIN _cdi_dedup cdi
          ON cal.data = cdi.data
        ORDER BY cal.data;
        """
    )

    dim_data = con.execute(
        """
        SELECT
            data,
            strftime(data, '%A') AS dia_semana,
            EXTRACT(ISODOW FROM data) AS num_dia_semana,
            EXTRACT(WEEK FROM data) AS semana,
            EXTRACT(MONTH FROM data) AS mes,
            EXTRACT(YEAR FROM data) AS ano
        FROM _calendario
        ORDER BY data
        """
    ).to_arrow_table()

    fato_cambio_diario = con.execute("SELECT * FROM _fato_cambio_diario ORDER BY data").to_arrow_table()

    # 4. Construir Fato Preço Diário com ASOF JOIN PTAX (regra última cotação conhecida)
    fato_preco_diario = con.execute(
        """
        WITH precos_dedup AS (
            SELECT
                data,
                product_id,
                group_id,
                acabamento,
                AVG(market_price) AS market_price,
                AVG(low_price) AS low_price,
                AVG(mid_price) AS mid_price,
                AVG(high_price) AS high_price,
                ANY_VALUE(moeda) AS moeda
            FROM silver_preco_diario
            GROUP BY data, product_id, group_id, acabamento
            ORDER BY data
        )
        SELECT
            p.data,
            p.product_id,
            p.group_id,
            p.acabamento,
            p.market_price,
            p.low_price,
            p.mid_price,
            p.high_price,
            p.moeda,
            c.data AS data_ptax,
            c.cotacao_compra,
            c.cotacao_venda,
            CASE
                WHEN p.market_price IS NULL THEN NULL
                ELSE p.market_price * c.cotacao_venda
            END AS market_price_brl
        FROM precos_dedup p
        ASOF JOIN _cambio_dedup c
          ON p.data >= c.data
        ORDER BY p.group_id, p.data, p.product_id, p.acabamento
        """
    ).to_arrow_table()

    # 5. Gravar esquema estrela em gold/group_id=24073/
    gold_prefix = f"gold/group_id={gid}"
    upload_arrow_parquet(storage, f"{gold_prefix}/dim_colecao.parquet", dim_colecao)
    upload_arrow_parquet(storage, f"{gold_prefix}/dim_produto.parquet", dim_produto)
    upload_arrow_parquet(storage, f"{gold_prefix}/dim_acabamento.parquet", dim_acabamento)
    upload_arrow_parquet(storage, f"{gold_prefix}/dim_data.parquet", dim_data)
    upload_arrow_parquet(storage, f"{gold_prefix}/fato_cambio_diario.parquet", fato_cambio_diario)
    upload_arrow_parquet(storage, f"{gold_prefix}/fato_preco_diario.parquet", fato_preco_diario)

    # 6. Simular Desafio da Carteira (com taxa 15% e sem taxa 0% para sensibilidade ATAM)
    df_preco_col = fato_preco_diario.to_pandas()
    df_preco_col = df_preco_col[df_preco_col["group_id"] == gid]

    df_prod_col = dim_produto.to_pandas()
    df_prod_col = df_prod_col[df_prod_col["group_id"] == gid]

    df_cambio = fato_cambio_diario.to_pandas()

    df_cart_15, df_comp = simulate_portfolios(
        df_preco_col, df_prod_col, df_cambio, group_id=gid, taxa_venda=TAXA_VENDA_PADRAO
    )
    df_cart_00, _ = simulate_portfolios(
        df_preco_col, df_prod_col, df_cambio, group_id=gid, taxa_venda=0.0
    )

    # Salvar detalhamento (ambas as taxas + flag de preço carregado + composição) na Gold do aluno
    df_cart_detalhada = pd.concat([df_cart_15, df_cart_00], ignore_index=True)
    upload_arrow_parquet(
        storage,
        f"{gold_prefix}/carteira_simulacao.parquet",
        pa.Table.from_pandas(df_cart_detalhada, preserve_index=False),
    )
    if not df_comp.empty:
        upload_arrow_parquet(
            storage,
            f"{gold_prefix}/carteira_composicao.parquet",
            pa.Table.from_pandas(df_comp, preserve_index=False),
        )

    # Salvar contrato comum da turma em gold_turma/carteira/group_id=24073/carteira.parquet
    cols_turma = ["data", "group_id", "carteira", "valor_brl", "retorno_acumulado", "taxa_venda"]
    tbl_turma = pa.Table.from_pandas(
        df_cart_15[cols_turma], schema=SCHEMA_GOLD_TURMA_CARTEIRA, preserve_index=False
    )
    upload_arrow_parquet(
        storage,
        f"gold_turma/carteira/group_id={gid}/carteira.parquet",
        tbl_turma,
    )

    con.close()
    logger.info("Camada Gold e Carteira da Turma reconstruídas com sucesso.")


def main() -> None:
    settings = load_settings()
    storage = LakeStorage(settings)
    rebuild_gold(settings, storage)


if __name__ == "__main__":
    main()