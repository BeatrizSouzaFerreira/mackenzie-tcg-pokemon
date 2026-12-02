from datetime import date

import pandas as pd

from src.gold import build_cambio_asof_df


def test_asof_join_semana_feriado_09_10_a_13_10():
    # PTAX só existe na sexta (09/10) e na terça (13/10) — sem boletim em 10/10, 11/10 e 12/10
    cambio_df = pd.DataFrame(
        [
            {"data": date(2026, 10, 9), "cotacao_compra": 5.00, "cotacao_venda": 5.02},
            {"data": date(2026, 10, 13), "cotacao_compra": 5.20, "cotacao_venda": 5.22},
        ]
    )

    precos_df = pd.DataFrame(
        [
            {"data": date(2026, 10, 9), "product_id": 1, "group_id": 24073, "acabamento": "Normal", "market_price": 10.0, "low_price": 9.0, "mid_price": 10.0, "high_price": 11.0, "moeda": "USD"},
            {"data": date(2026, 10, 10), "product_id": 1, "group_id": 24073, "acabamento": "Normal", "market_price": 10.0, "low_price": 9.0, "mid_price": 10.0, "high_price": 11.0, "moeda": "USD"},
            {"data": date(2026, 10, 11), "product_id": 1, "group_id": 24073, "acabamento": "Normal", "market_price": 10.0, "low_price": 9.0, "mid_price": 10.0, "high_price": 11.0, "moeda": "USD"},
            {"data": date(2026, 10, 12), "product_id": 1, "group_id": 24073, "acabamento": "Normal", "market_price": None, "low_price": None, "mid_price": None, "high_price": None, "moeda": "USD"},
            {"data": date(2026, 10, 13), "product_id": 1, "group_id": 24073, "acabamento": "Normal", "market_price": 10.0, "low_price": 9.0, "mid_price": 10.0, "high_price": 11.0, "moeda": "USD"},
        ]
    )

    res = build_cambio_asof_df(precos_df, cambio_df).sort_values("data").reset_index(drop=True)
    res["data"] = pd.to_datetime(res["data"]).dt.date
    res["data_ptax"] = pd.to_datetime(res["data_ptax"]).dt.date

    # 09/10, 10/10 (sáb), 11/10 (dom) e 12/10 (feriado) devem todos usar a PTAX de 09/10
    for idx in (0, 1, 2, 3):
        assert res.loc[idx, "data_ptax"] == date(2026, 10, 9)
        assert res.loc[idx, "cotacao_venda"] == 5.02

    # Preço nulo no dia 12/10 continua nulo em reais
    assert pd.isna(res.loc[3, "market_price_brl"])

    # Terça (13/10) passa a usar a nova PTAX de 13/10
    assert res.loc[4, "data_ptax"] == date(2026, 10, 13)
    assert round(float(res.loc[4, "market_price_brl"]), 2) == 52.20