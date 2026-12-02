import io
from typing import Any

import altair as alt
import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import streamlit as st

from src.config import load_settings
from src.storage import LakeStorage

st.set_page_config(
    page_title="Pokémon TCG como Ativo — SV09: Journey Together",
    page_icon="🃏",
    layout="wide",
)

MINHA_COLECAO_ID = 24073
RARIDADES_BASICAS = {"common", "uncommon", "rare", "code card", "", "none", "nan"}


@st.cache_data(ttl=600)
def load_gold_data() -> dict[str, pd.DataFrame]:
    settings = load_settings()
    storage = LakeStorage(settings)
    prefix = f"gold/group_id={settings.group_id}"

    def read_pq(key: str) -> pd.DataFrame:
        raw = storage.download_bytes(key)
        return pq.read_table(io.BytesIO(raw)).to_pandas()

    data = {
        "dim_colecao": read_pq(f"{prefix}/dim_colecao.parquet"),
        "dim_produto": read_pq(f"{prefix}/dim_produto.parquet"),
        "dim_acabamento": read_pq(f"{prefix}/dim_acabamento.parquet"),
        "dim_data": read_pq(f"{prefix}/dim_data.parquet"),
        "fato_cambio": read_pq(f"{prefix}/fato_cambio_diario.parquet"),
        "fato_preco": read_pq(f"{prefix}/fato_preco_diario.parquet"),
        "carteira_sim": read_pq(f"{prefix}/carteira_simulacao.parquet"),
    }

    comp_key = f"{prefix}/carteira_composicao.parquet"
    if storage.object_exists(comp_key):
        data["carteira_comp"] = read_pq(comp_key)
    else:
        data["carteira_comp"] = pd.DataFrame()

    turma_keys = [
        k for k in storage.list_keys("gold_turma/carteira/") if k.endswith(".parquet")
    ]
    turma_frames: list[pd.DataFrame] = []
    req_cols = {"data", "group_id", "carteira", "valor_brl", "retorno_acumulado", "taxa_venda"}
    for key in turma_keys:
        try:
            df_t = read_pq(key)
            df_t.columns = [c.lower() for c in df_t.columns]
            if req_cols.issubset(set(df_t.columns)):
                turma_frames.append(df_t[list(req_cols)].copy())
        except Exception:
            continue

    data["carteira_turma"] = (
        pd.concat(turma_frames, ignore_index=True) if turma_frames else pd.DataFrame()
    )

    for key in ("fato_preco", "fato_cambio", "carteira_sim", "carteira_turma"):
        if not data[key].empty and "data" in data[key].columns:
            data[key]["data"] = pd.to_datetime(data[key]["data"])

    return data


def calc_max_drawdown(series: pd.Series) -> float:
    if series.empty:
        return 0.0
    pico = series.cummax()
    queda = (series / pico) - 1.0
    return float(queda.min())


try:
    dados = load_gold_data()
except Exception as exc:
    st.error(f"Erro ao carregar camada Gold do RustFS: {exc}")
    st.stop()

dim_colecao = dados["dim_colecao"]
dim_produto = dados["dim_produto"]
fato_cambio = dados["fato_cambio"]
fato_preco = dados["fato_preco"]
carteira_sim = dados["carteira_sim"]
carteira_comp = dados["carteira_comp"]
carteira_turma = dados["carteira_turma"]

# --- Barra Lateral ---
st.sidebar.title("Configurações")
moeda_opcao = st.sidebar.radio("Moeda de exibição", ["BRL (R$)", "USD (US$)"])
moeda = "BRL" if "BRL" in moeda_opcao else "USD"
price_col = "market_price_brl" if moeda == "BRL" else "market_price"
simbolo = "R$" if moeda == "BRL" else "US$"

colecoes_disponiveis = dim_colecao.sort_values("group_id").copy()
colecoes_disponiveis["label"] = (
    colecoes_disponiveis["sigla"].fillna("")
    + " — "
    + colecoes_disponiveis["nome"].fillna("")
    + " ("
    + colecoes_disponiveis["group_id"].astype(str)
    + ")"
)
labels = colecoes_disponiveis["label"].tolist()
gids = colecoes_disponiveis["group_id"].tolist()
default_idx = gids.index(MINHA_COLECAO_ID) if MINHA_COLECAO_ID in gids else 0

colecao_label = st.sidebar.selectbox(
    "Coleção em destaque (P1 e P2)",
    options=labels,
    index=default_idx,
    help="Padrão: sua coleção principal (SV09: Journey Together — 24073).",
)
selected_gid = gids[labels.index(colecao_label)]

st.sidebar.markdown("---")
st.sidebar.caption(
    "**Coleção da aluna:** SV09: Journey Together (`JTG`, `group_id=24073`)\n\n"
    "**Responsável:** Beatriz de Souza Ferreira\n\n"
    "**Filtros mínimos:** sempre em USD para manter a cesta estável frente ao câmbio."
)

# --- Cabeçalho ---
st.title("🃏 Cartas Pokémon como Ativo de Coleção")
st.caption(
    "MBA Engenharia de Dados (Mackenzie) · Lakehouse DuckDB + Parquet no RustFS · "
    "Conversão PTAX via ASOF JOIN (`p.data >= c.data`)"
)

preco_sel = fato_preco[fato_preco["group_id"] == selected_gid].merge(
    dim_produto[dim_produto["group_id"] == selected_gid],
    on=["product_id", "group_id"],
    how="left",
)
dias_sel = sorted(preco_sel["data"].dropna().unique())
n_dias_sel = len(dias_sel)

c1, c2, c3, c4 = st.columns(4)
c1.metric("Coleções na turma", len(dim_colecao))
c2.metric(
    "Produtos na coleção em foco",
    int(dim_produto[dim_produto["group_id"] == selected_gid]["product_id"].nunique()),
)
c3.metric("Dias coletados (coleção em foco)", n_dias_sel)
ultima_ptax = fato_cambio.sort_values("data").iloc[-1]
c4.metric(
    "Última PTAX venda",
    f"R$ {ultima_ptax['cotacao_venda']:.4f}",
    f"Boletim {ultima_ptax['data_ptax'].strftime('%d/%m/%Y')}",
)

if n_dias_sel < 2:
    st.info(
        "A coleção selecionada ainda possui **1 dia de histórico** (coleta iniciada em 02/12/2026). "
        "As variações percentuais serão 0% até a próxima coleta diária automática às 18h30. "
        "Você pode trocar a coleção na barra lateral para explorar séries mais longas da turma."
    )

tabs = st.tabs(
    [
        "1. Maiores Altas e Quedas",
        "2. Selado vs. Cartas",
        "3. Ranking da Turma",
        "4. Concentração por Raridade",
        "5. Risco × Retorno",
        "🏆 Desafio Carteira R$ 1.000",
    ]
)

# =====================================================================
# PERGUNTA 1: Maiores valorizações e desvalorizações (decompostas)
# =====================================================================
with tabs[0]:
    st.subheader("1. Quais cartas mais valorizaram e quais mais desvalorizaram?")
    st.caption(
        "Apenas cartas avulsas com preço inicial > US$ 1,00 (excluindo `Code Card`). "
        "Decomposição: `(1 + r_brl) = (1 + r_usd) × (1 + r_cambio)`."
    )

    cartas_p1 = preco_sel[
        (preco_sel["tipo_produto"] == "carta")
        & (preco_sel["raridade"].fillna("").str.lower() != "code card")
        & (preco_sel["market_price"].notna())
    ].sort_values("data")

    if cartas_p1.empty:
        st.warning("Sem dados de cartas com preço para esta coleção.")
    else:
        primeiro = cartas_p1.groupby(["product_id", "acabamento"], as_index=False).first()
        ultimo = cartas_p1.groupby(["product_id", "acabamento"], as_index=False).last()

        comp = primeiro.merge(
            ultimo,
            on=["product_id", "acabamento"],
            suffixes=("_ini", "_fim"),
        )
        comp = comp[comp["market_price_ini"] > 1.0].copy()

        comp["r_usd"] = (comp["market_price_fim"] / comp["market_price_ini"]) - 1.0
        comp["r_cambio"] = (comp["cotacao_venda_fim"] / comp["cotacao_venda_ini"]) - 1.0
        comp["efeito_cruzado"] = comp["r_usd"] * comp["r_cambio"]
        comp["r_brl"] = (comp["market_price_brl_fim"] / comp["market_price_brl_ini"]) - 1.0

        var_col = "r_brl" if moeda == "BRL" else "r_usd"
        ini_col = "market_price_brl_ini" if moeda == "BRL" else "market_price_ini"
        fim_col = "market_price_brl_fim" if moeda == "BRL" else "market_price_fim"

        def format_p1_table(df_in: pd.DataFrame) -> pd.DataFrame:
            out = df_in[
                [
                    "image_url_fim",
                    "nome_fim",
                    "acabamento",
                    "raridade_fim",
                    ini_col,
                    fim_col,
                    var_col,
                    "r_usd",
                    "r_cambio",
                    "efeito_cruzado",
                    "url_fim",
                ]
            ].copy()
            out.columns = [
                "Imagem",
                "Carta",
                "Acabamento",
                "Raridade",
                f"Inicial ({simbolo})",
                f"Atual ({simbolo})",
                f"Variação {moeda} (%)",
                "Efeito Carta (%)",
                "Efeito Câmbio (%)",
                "Efeito Cruzado (%)",
                "TCGplayer",
            ]
            for c in [
                f"Variação {moeda} (%)",
                "Efeito Carta (%)",
                "Efeito Câmbio (%)",
                "Efeito Cruzado (%)",
            ]:
                out[c] = (out[c] * 100.0).round(2)
            out[f"Inicial ({simbolo})"] = out[f"Inicial ({simbolo})"].round(2)
            out[f"Atual ({simbolo})"] = out[f"Atual ({simbolo})"].round(2)
            return out

        col_cfg = {
            "Imagem": st.column_config.ImageColumn("Carta", width="small"),
            "TCGplayer": st.column_config.LinkColumn("Link", display_text="Abrir"),
        }

        col_a, col_b = st.columns(2)
        with col_a:
            st.markdown("#### Top 10 Maiores Altas")
            top_altas = comp.sort_values(var_col, ascending=False).head(10)
            st.dataframe(
                format_p1_table(top_altas),
                column_config=col_cfg,
                hide_index=True,
                use_container_width=True,
            )
        with col_b:
            st.markdown("#### Top 10 Maiores Quedas")
            top_quedas = comp.sort_values(var_col, ascending=True).head(10)
            st.dataframe(
                format_p1_table(top_quedas),
                column_config=col_cfg,
                hide_index=True,
                use_container_width=True,
            )

# =====================================================================
# PERGUNTA 2: Selado vs. Cartas Avulsas (Double Rare em diante)
# =====================================================================
with tabs[1]:
    st.subheader("2. O produto selado guardou valor melhor que as cartas avulsas?")
    st.caption(
        f"Índice base 100 no primeiro dia ({moeda}): média dos produtos selados contra a soma das cartas de raridade Double Rare em diante."
    )

    selados_p2 = (
        preco_sel[(preco_sel["tipo_produto"] == "selado") & (preco_sel[price_col].notna())]
        .groupby("data", as_index=False)[price_col]
        .mean()
        .rename(columns={price_col: "valor"})
    )
    selados_p2["Serie"] = "Selados (média)"

    cartas_dr = preco_sel[
        (preco_sel["tipo_produto"] == "carta")
        & (~preco_sel["raridade"].fillna("").str.strip().str.lower().isin(RARIDADES_BASICAS))
        & (preco_sel[price_col].notna())
    ]
    cartas_dr_dia = (
        cartas_dr.groupby(["data", "product_id"], as_index=False)[price_col]
        .max()
        .groupby("data", as_index=False)[price_col]
        .sum()
        .rename(columns={price_col: "valor"})
    )
    cartas_dr_dia["Serie"] = "Cartas Double Rare+ (soma)"

    series_p2 = []
    for df_s in (selados_p2, cartas_dr_dia):
        if not df_s.empty:
            df_s = df_s.sort_values("data").copy()
            base = float(df_s.iloc[0]["valor"])
            if base > 0:
                df_s["Indice (Base 100)"] = (df_s["valor"] / base) * 100.0
                series_p2.append(df_s)

    if series_p2:
        df_p2 = pd.concat(series_p2, ignore_index=True)
        chart_p2 = (
            alt.Chart(df_p2)
            .mark_line(point=True)
            .encode(
                x=alt.X("data:T", title="Data"),
                y=alt.Y("Indice (Base 100):Q", scale=alt.Scale(zero=False)),
                color=alt.Color("Serie:N", title="Segmento"),
                tooltip=[
                    "data:T",
                    "Serie:N",
                    alt.Tooltip("valor:Q", format=",.2f", title=f"Valor ({simbolo})"),
                    alt.Tooltip("Indice (Base 100):Q", format=".2f"),
                ],
            )
            .properties(height=380)
        )
        st.altair_chart(chart_p2, use_container_width=True)

        st.markdown("#### Produtos selados monitorados nesta coleção (último dia)")
        ult_data = preco_sel["data"].max()
        vitrine_sel = preco_sel[
            (preco_sel["data"] == ult_data) & (preco_sel["tipo_produto"] == "selado")
        ][["image_url", "nome", "categoria_selado", price_col, "url"]].sort_values(
            price_col, ascending=False
        )
        vitrine_sel.columns = ["Imagem", "Produto", "Categoria", f"Preço ({simbolo})", "TCGplayer"]
        st.dataframe(
            vitrine_sel,
            column_config={
                "Imagem": st.column_config.ImageColumn("Produto", width="small"),
                "TCGplayer": st.column_config.LinkColumn("Link", display_text="Abrir"),
            },
            hide_index=True,
            use_container_width=True,
        )
    else:
        st.warning("Dados insuficientes para calcular o comparativo selado vs. cartas.")

# =====================================================================
# PERGUNTA 3: Qual coleção da turma valorizou mais?
# =====================================================================
with tabs[2]:
    st.subheader("3. Qual coleção da turma valorizou mais no período?")
    st.caption(
        f"Soma do preço ({moeda}) de um exemplar de cada carta (excluindo `Code Card`) em índice base 100, junto com a PTAX em base 100."
    )

    todas_cartas = fato_preco.merge(
        dim_produto[["product_id", "group_id", "tipo_produto", "raridade"]],
        on=["product_id", "group_id"],
        how="left",
    )
    todas_cartas = todas_cartas[
        (todas_cartas["tipo_produto"] == "carta")
        & (todas_cartas["raridade"].fillna("").str.lower() != "code card")
        & (todas_cartas[price_col].notna())
    ]

    valor_col_dia = (
        todas_cartas.groupby(["group_id", "data", "product_id"], as_index=False)[price_col]
        .max()
        .groupby(["group_id", "data"], as_index=False)[price_col]
        .sum()
        .merge(dim_colecao[["group_id", "sigla", "nome"]], on="group_id", how="left")
    )

    linhas_p3 = []
    for gid, grp in valor_col_dia.groupby("group_id"):
        grp = grp.sort_values("data").copy()
        base = float(grp.iloc[0][price_col])
        if base > 0:
            grp["Indice"] = (grp[price_col] / base) * 100.0
            sigla = grp.iloc[0]["sigla"] or str(gid)
            marcador = "★ " if gid == MINHA_COLECAO_ID else ""
            grp["Serie"] = f"{marcador}{sigla} ({gid})"
            grp["Destaque"] = "Minha Coleção" if gid == MINHA_COLECAO_ID else "Turma"
            linhas_p3.append(
                grp[["data", "Serie", "Indice", "Destaque", price_col]].rename(
                    columns={price_col: "valor"}
                )
            )

    if linhas_p3:
        df_cols = pd.concat(linhas_p3, ignore_index=True)
        ptax_periodo = fato_cambio[
            (fato_cambio["data"] >= df_cols["data"].min())
            & (fato_cambio["data"] <= df_cols["data"].max())
        ].sort_values("data").copy()
        if not ptax_periodo.empty:
            ptax_base = float(ptax_periodo.iloc[0]["cotacao_venda"])
            ptax_periodo["Indice"] = (ptax_periodo["cotacao_venda"] / ptax_base) * 100.0
            ptax_periodo["Serie"] = "PTAX (USD/BRL)"
            ptax_periodo["Destaque"] = "Referência"
            ptax_periodo["valor"] = ptax_periodo["cotacao_venda"]
            df_p3 = pd.concat(
                [df_cols, ptax_periodo[["data", "Serie", "Indice", "Destaque", "valor"]]],
                ignore_index=True,
            )
        else:
            df_p3 = df_cols

        chart_p3 = (
            alt.Chart(df_p3)
            .mark_line(point=True)
            .encode(
                x=alt.X("data:T", title="Data"),
                y=alt.Y("Indice:Q", title="Índice (Base 100)", scale=alt.Scale(zero=False)),
                color=alt.Color("Serie:N", title="Coleção / Referência"),
                strokeWidth=alt.condition(
                    alt.datum.Destaque == "Minha Coleção", alt.value(4), alt.value(2)
                ),
                tooltip=[
                    "data:T",
                    "Serie:N",
                    alt.Tooltip("Indice:Q", format=".2f"),
                    alt.Tooltip("valor:Q", format=",.2f"),
                ],
            )
            .properties(height=420)
        )
        st.altair_chart(chart_p3, use_container_width=True)

        resumo_p3 = (
            df_cols.sort_values("data")
            .groupby("Serie", as_index=False)
            .agg(
                Primeiro_Dia=("data", "first"),
                Ultimo_Dia=("data", "last"),
                Valor_Atual=("valor", "last"),
                Indice_Atual=("Indice", "last"),
            )
            .sort_values("Indice_Atual", ascending=False)
        )
        resumo_p3["Variação (%)"] = (resumo_p3["Indice_Atual"] - 100.0).round(2)
        resumo_p3["Valor_Atual"] = resumo_p3["Valor_Atual"].round(2)
        st.dataframe(resumo_p3, hide_index=True, use_container_width=True)

# =====================================================================
# PERGUNTA 4: Onde está concentrado o valor de cada coleção?
# =====================================================================
with tabs[3]:
    st.subheader("4. Onde está concentrado o valor de cada coleção?")
    st.caption(
        "Participação de cada raridade no valor total das cartas no último dia (excluindo `Code Card`) "
        "e quantas cartas somam 80% do valor total."
    )

    ult_por_col = todas_cartas.groupby("group_id", as_index=False)["data"].max()
    ult_cartas = todas_cartas.merge(ult_por_col, on=["group_id", "data"], how="inner")
    ult_cartas = (
        ult_cartas.groupby(["group_id", "product_id", "raridade"], as_index=False, dropna=False)[
            price_col
        ]
        .max()
        .merge(dim_colecao[["group_id", "sigla", "nome"]], on="group_id", how="left")
    )
    ult_cartas["raridade"] = ult_cartas["raridade"].fillna("Sem Raridade")
    ult_cartas["Colecao"] = (
        ult_cartas["sigla"].fillna("") + " (" + ult_cartas["group_id"].astype(str) + ")"
    )

    if not ult_cartas.empty:
        rar_agg = ult_cartas.groupby(["Colecao", "raridade"], as_index=False)[price_col].sum()
        tot_col = rar_agg.groupby("Colecao")[price_col].transform("sum")
        rar_agg["Participacao"] = rar_agg[price_col] / tot_col

        pareto_rows = []
        for col_name, grp in ult_cartas.groupby("Colecao"):
            grp_s = grp.sort_values(price_col, ascending=False).copy()
            total_val = grp_s[price_col].sum()
            if total_val > 0:
                grp_s["acum"] = grp_s[price_col].cumsum() / total_val
                n_80 = min(int((grp_s["acum"] < 0.80).sum() + 1), len(grp_s))
                pareto_rows.append(
                    {
                        "Coleção": col_name,
                        "Cartas para 80% do valor": n_80,
                        "Total de cartas com preço": len(grp_s),
                        "% das cartas": round((n_80 / len(grp_s)) * 100.0, 1),
                        f"Valor total ({simbolo})": round(total_val, 2),
                    }
                )

        col_g, col_t = st.columns([2, 1])
        with col_g:
            chart_p4 = (
                alt.Chart(rar_agg)
                .mark_bar()
                .encode(
                    x=alt.X("Colecao:N", title="Coleção"),
                    y=alt.Y(
                        "Participacao:Q",
                        stack="normalize",
                        axis=alt.Axis(format="%"),
                        title="Participação no Valor",
                    ),
                    color=alt.Color("raridade:N", title="Raridade"),
                    tooltip=[
                        "Colecao:N",
                        "raridade:N",
                        alt.Tooltip("Participacao:Q", format=".1%"),
                        alt.Tooltip(f"{price_col}:Q", format=",.2f", title=f"Valor ({simbolo})"),
                    ],
                )
                .properties(height=420)
            )
            st.altair_chart(chart_p4, use_container_width=True)
        with col_t:
            st.markdown("#### Concentração (regra 80%)")
            st.dataframe(
                pd.DataFrame(pareto_rows).sort_values("Cartas para 80% do valor"),
                hide_index=True,
                use_container_width=True,
            )

        st.markdown("#### Top 10 cartas mais valiosas da coleção em foco (com imagem)")
        top_val = (
            preco_sel[
                (preco_sel["data"] == preco_sel["data"].max())
                & (preco_sel["tipo_produto"] == "carta")
                & (preco_sel["raridade"].fillna("").str.lower() != "code card")
            ]
            .sort_values(price_col, ascending=False)
            .drop_duplicates("product_id")
            .head(10)[["image_url", "nome", "raridade", "numero", price_col, "url"]]
        )
        top_val.columns = ["Imagem", "Carta", "Raridade", "Número", f"Preço ({simbolo})", "TCGplayer"]
        st.dataframe(
            top_val,
            column_config={
                "Imagem": st.column_config.ImageColumn("Carta", width="small"),
                "TCGplayer": st.column_config.LinkColumn("Link", display_text="Abrir"),
            },
            hide_index=True,
            use_container_width=True,
        )

# =====================================================================
# PERGUNTA 5: Risco x Retorno das cartas da turma (> US$ 5)
# =====================================================================
with tabs[4]:
    st.subheader("5. Quais cartas da turma deram mais retorno para o risco assumido?")
    st.caption(
        f"Cartas com preço inicial > US$ 5,00 (filtro em USD). Retorno no período ({moeda}) vs. volatilidade (desvio-padrão dos retornos diários)."
    )

    cartas_p5 = fato_preco.merge(
        dim_produto[
            ["product_id", "group_id", "nome", "tipo_produto", "raridade", "image_url", "url"]
        ],
        on=["product_id", "group_id"],
        how="left",
    ).merge(dim_colecao[["group_id", "sigla"]], on="group_id", how="left")

    cartas_p5 = cartas_p5[
        (cartas_p5["tipo_produto"] == "carta")
        & (cartas_p5["raridade"].fillna("").str.lower() != "code card")
        & (cartas_p5["market_price"].notna())
        & (cartas_p5[price_col].notna())
    ].sort_values("data")

    rows_rr: list[dict[str, Any]] = []
    for (gid, pid, acab), grp in cartas_p5.groupby(["group_id", "product_id", "acabamento"]):
        if len(grp) < 3:
            continue
        p0_usd = float(grp.iloc[0]["market_price"])
        if p0_usd <= 5.0:
            continue
        serie = grp[price_col].astype(float)
        ret_periodo = (serie.iloc[-1] / serie.iloc[0]) - 1.0
        ret_diario = serie.pct_change().dropna()
        vol = float(ret_diario.std()) if len(ret_diario) >= 2 else 0.0
        rows_rr.append(
            {
                "Coleção": f"{grp.iloc[0]['sigla']} ({gid})",
                "Carta": grp.iloc[0]["nome"],
                "Acabamento": acab,
                "Raridade": grp.iloc[0]["raridade"],
                "Retorno (%)": round(ret_periodo * 100.0, 2),
                "Volatilidade (%)": round(vol * 100.0, 2),
                "Indice_Ret_Risco": round(ret_periodo / vol, 2) if vol > 0 else np.nan,
                f"Preço Atual ({simbolo})": round(float(serie.iloc[-1]), 2),
                "Imagem": grp.iloc[0]["image_url"],
                "TCGplayer": grp.iloc[0]["url"],
            }
        )

    df_rr = pd.DataFrame(rows_rr)
    if df_rr.empty:
        st.info("Ainda não há cartas com pelo menos 3 dias de coleta acima de US$ 5,00.")
    else:
        chart_p5 = (
            alt.Chart(df_rr)
            .mark_circle(size=85, opacity=0.8)
            .encode(
                x=alt.X("Volatilidade (%):Q", title="Volatilidade diária (%) — Risco"),
                y=alt.Y("Retorno (%):Q", title=f"Retorno no período ({moeda}, %)"),
                color=alt.Color("Coleção:N"),
                tooltip=[
                    "Carta:N",
                    "Coleção:N",
                    "Acabamento:N",
                    "Retorno (%):Q",
                    "Volatilidade (%):Q",
                    f"Preço Atual ({simbolo}):Q",
                ],
            )
            .interactive()
            .properties(height=420)
        )
        st.altair_chart(chart_p5, use_container_width=True)

        st.markdown("#### Destaques: Melhor relação Retorno / Risco")
        top_rr = (
            df_rr.dropna(subset=["Indice_Ret_Risco"])
            .sort_values("Indice_Ret_Risco", ascending=False)
            .head(15)
        )
        st.dataframe(
            top_rr[
                [
                    "Imagem",
                    "Carta",
                    "Coleção",
                    "Acabamento",
                    f"Preço Atual ({simbolo})",
                    "Retorno (%)",
                    "Volatilidade (%)",
                    "Indice_Ret_Risco",
                    "TCGplayer",
                ]
            ],
            column_config={
                "Imagem": st.column_config.ImageColumn("Carta", width="small"),
                "TCGplayer": st.column_config.LinkColumn("Link", display_text="Abrir"),
            },
            hide_index=True,
            use_container_width=True,
        )

# =====================================================================
# DESAFIO: A CARTEIRA DO COLECIONADOR (R$ 1.000,00) + PLACAR DA TURMA
# =====================================================================
with tabs[5]:
    st.subheader("🏆 Desafio: Carteira de R$ 1.000,00 — SV09: Journey Together (24073)")
    st.caption(
        "Compra em unidades inteiras pela PTAX de venda no dia 1; sobra em caixa rende CDI em dias úteis; "
        "liquidação diária pela PTAX de compra descontada a taxa de venda (15% padrão ADR-002 vs. 0% sensibilidade ATAM)."
    )

    taxa_escolha = st.radio(
        "Cenário de taxa de venda do marketplace (Sensibilidade ATAM):",
        options=["Com taxa de venda (15% — padrão ADR-002)", "Sem taxa de venda (0% — referência)"],
        horizontal=True,
    )
    taxa_val = 0.15 if "15%" in taxa_escolha else 0.0

    sim_fisicas = carteira_sim[
        (carteira_sim["carteira"].isin(["selado", "cesta_raras", "propria"]))
        & (np.isclose(carteira_sim["taxa_venda"], taxa_val))
    ]
    sim_bench = carteira_sim[carteira_sim["carteira"].isin(["dolar", "cdi"])].drop_duplicates(
        ["data", "carteira"]
    )
    sim_view = pd.concat([sim_fisicas, sim_bench], ignore_index=True).sort_values("data")

    if not sim_view.empty:
        chart_cart = (
            alt.Chart(sim_view)
            .mark_line(point=True)
            .encode(
                x=alt.X("data:T", title="Data"),
                y=alt.Y("valor_brl:Q", title="Valor de Liquidação (R$)", scale=alt.Scale(zero=False)),
                color=alt.Color("carteira:N", title="Carteira"),
                tooltip=[
                    "data:T",
                    "carteira:N",
                    alt.Tooltip("valor_brl:Q", format=",.2f", title="Valor (R$)"),
                    alt.Tooltip("retorno_acumulado:Q", format=".2%", title="Retorno"),
                    "usou_preco_carregado:N",
                ],
            )
            .properties(height=360)
        )
        st.altair_chart(chart_cart, use_container_width=True)

        cdi_df = sim_view[sim_view["carteira"] == "cdi"].sort_values("data")
        ret_cdi_final = float(cdi_df.iloc[-1]["retorno_acumulado"]) if not cdi_df.empty else 0.0

        metricas_cart = []
        for nome_c, grp in sim_view.groupby("carteira"):
            grp = grp.sort_values("data")
            ret_acum = float(grp.iloc[-1]["retorno_acumulado"])
            val_final = float(grp.iloc[-1]["valor_brl"])
            dd = calc_max_drawdown(grp["valor_brl"])
            dias_carr = (
                int(grp["usou_preco_carregado"].sum())
                if "usou_preco_carregado" in grp.columns
                else 0
            )
            metricas_cart.append(
                {
                    "Carteira": nome_c,
                    "Valor Final (R$)": round(val_final, 2),
                    "Retorno Acumulado (%)": round(ret_acum * 100.0, 2),
                    "Excesso sobre o CDI (p.p.)": round((ret_acum - ret_cdi_final) * 100.0, 2),
                    "Perda Máxima (%)": round(dd * 100.0, 2),
                    "Dias com preço carregado": dias_carr,
                }
            )
        st.markdown("#### Métricas de Desempenho das Carteiras")
        st.dataframe(
            pd.DataFrame(metricas_cart).sort_values("Valor Final (R$)", ascending=False),
            hide_index=True,
            use_container_width=True,
        )

    if not carteira_comp.empty:
        st.markdown("#### Composição montada no Dia 1 (unidades inteiras)")
        comp_enr = carteira_comp.merge(
            dim_produto[dim_produto["group_id"] == MINHA_COLECAO_ID][
                ["product_id", "image_url", "url"]
            ],
            on="product_id",
            how="left",
        )
        comp_show = comp_enr[
            [
                "carteira",
                "image_url",
                "nome",
                "acabamento",
                "tipo_produto",
                "unidades",
                "preco_compra_usd",
                "custo_total_brl",
                "url",
            ]
        ].copy()
        comp_show.columns = [
            "Carteira",
            "Imagem",
            "Produto",
            "Acabamento",
            "Tipo",
            "Unidades",
            "Preço Compra (US$)",
            "Custo Total (R$)",
            "TCGplayer",
        ]
        comp_show["Preço Compra (US$)"] = comp_show["Preço Compra (US$)"].round(2)
        comp_show["Custo Total (R$)"] = comp_show["Custo Total (R$)"].round(2)
        st.dataframe(
            comp_show,
            column_config={
                "Imagem": st.column_config.ImageColumn("Item", width="small"),
                "TCGplayer": st.column_config.LinkColumn("Link", display_text="Abrir"),
            },
            hide_index=True,
            use_container_width=True,
        )

    st.markdown("---")
    st.markdown("#### 🏅 Placar da Turma (`gold_turma/carteira/`)")
    if carteira_turma.empty:
        st.info("Ainda não há arquivos publicados pela turma em `gold_turma/carteira/`.")
    else:
        ult_turma = (
            carteira_turma.sort_values("data")
            .groupby(["group_id", "carteira"], as_index=False)
            .last()
        )
        piv = ult_turma.pivot(index="group_id", columns="carteira", values="retorno_acumulado")

        n_selado_ganhou_cdi = (
            int((piv["selado"] > piv["cdi"]).sum())
            if {"selado", "cdi"}.issubset(piv.columns)
            else 0
        )
        n_raras_ganhou_dolar = (
            int((piv["cesta_raras"] > piv["dolar"]).sum())
            if {"cesta_raras", "dolar"}.issubset(piv.columns)
            else 0
        )

        dd_rows = []
        for (gid, cart), grp in carteira_turma.sort_values("data").groupby(
            ["group_id", "carteira"]
        ):
            dd_rows.append(
                {
                    "group_id": gid,
                    "carteira": cart,
                    "perda_maxima": calc_max_drawdown(grp["valor_brl"]),
                }
            )
        df_dd = pd.DataFrame(dd_rows)

        p1, p2, p3 = st.columns(3)
        p1.metric("Coleções onde Selado venceu CDI", f"{n_selado_ganhou_cdi} / {len(piv)}")
        p2.metric("Coleções onde Cesta Raras venceu Dólar", f"{n_raras_ganhou_dolar} / {len(piv)}")
        if not df_dd.empty:
            melhor_dd = df_dd.sort_values("perda_maxima", ascending=False).iloc[0]
            p3.metric(
                "Menor Perda Máxima da Turma",
                f"{melhor_dd['perda_maxima'] * 100:.2f}%",
                f"group_id={int(melhor_dd['group_id'])} ({melhor_dd['carteira']})",
            )

        tabela_turma = (
            ult_turma.merge(dim_colecao[["group_id", "sigla", "nome"]], on="group_id", how="left")
            .assign(Retorno_Pct=lambda d: (d["retorno_acumulado"] * 100.0).round(2))
            .assign(Valor_BRL=lambda d: d["valor_brl"].round(2))
        )
        st.dataframe(
            tabela_turma[
                ["group_id", "sigla", "carteira", "Valor_BRL", "Retorno_Pct", "taxa_venda"]
            ].sort_values(["group_id", "Valor_BRL"], ascending=[True, False]),
            hide_index=True,
            use_container_width=True,
        )