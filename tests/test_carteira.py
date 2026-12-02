from datetime import date

import pandas as pd

from src.gold import simulate_portfolios


def _base_fixtures():
    dim_prod = pd.DataFrame(
        [
            {"product_id": 1, "nome": "SV09 Booster Box", "tipo_produto": "selado", "raridade": None, "image_url": "", "url": ""},
            {"product_id": 2, "nome": "Card A", "tipo_produto": "carta", "raridade": "Special Illustration Rare", "image_url": "", "url": ""},
            {"product_id": 3, "nome": "Card B", "tipo_produto": "carta", "raridade": "Ultra Rare", "image_url": "", "url": ""},
        ]
    )

    cambio_1dia = pd.DataFrame(
        [{"data": date(2026, 10, 9), "data_ptax": date(2026, 10, 9), "cotacao_compra": 5.00, "cotacao_venda": 5.00, "taxa_cdi": 0.05}]
    )
    precos_1dia = pd.DataFrame(
        [
            {"data": date(2026, 10, 9), "product_id": 1, "group_id": 24073, "acabamento": "Normal", "market_price": 100.0, "cotacao_venda": 5.00},
            {"data": date(2026, 10, 9), "product_id": 2, "group_id": 24073, "acabamento": "Holofoil", "market_price": 18.0, "cotacao_venda": 5.00},
            {"data": date(2026, 10, 9), "product_id": 3, "group_id": 24073, "acabamento": "Holofoil", "market_price": 10.0, "cotacao_venda": 5.00},
        ]
    )
    return dim_prod, cambio_1dia, precos_1dia


def test_carteira_sem_vazamento_de_futuro():
    dim_prod, cambio_1dia, precos_1dia = _base_fixtures()
    _, comp_d1 = simulate_portfolios(precos_1dia, dim_prod, cambio_1dia, group_id=24073)

    # Acrescentar dia futuro onde Card B explode para US$ 500 — composição não pode mudar!
    cambio_2dias = pd.concat(
        [
            cambio_1dia,
            pd.DataFrame([{"data": date(2026, 10, 10), "data_ptax": date(2026, 10, 9), "cotacao_compra": 5.00, "cotacao_venda": 5.00, "taxa_cdi": 0.0}]),
        ],
        ignore_index=True,
    )
    precos_2dias = pd.concat(
        [
            precos_1dia,
            pd.DataFrame(
                [
                    {"data": date(2026, 10, 10), "product_id": 1, "group_id": 24073, "acabamento": "Normal", "market_price": 100.0, "cotacao_venda": 5.00},
                    {"data": date(2026, 10, 10), "product_id": 2, "group_id": 24073, "acabamento": "Holofoil", "market_price": 5.0, "cotacao_venda": 5.00},
                    {"data": date(2026, 10, 10), "product_id": 3, "group_id": 24073, "acabamento": "Holofoil", "market_price": 500.0, "cotacao_venda": 5.00},
                ]
            ),
        ],
        ignore_index=True,
    )
    _, comp_d2 = simulate_portfolios(precos_2dias, dim_prod, cambio_2dias, group_id=24073)

    pd.testing.assert_frame_equal(
        comp_d1.sort_values(["carteira", "product_id"]).reset_index(drop=True),
        comp_d2.sort_values(["carteira", "product_id"]).reset_index(drop=True),
    )


def test_cdi_nao_rende_em_fim_de_semana_e_preco_ausente_usa_carregado():
    dim_prod, _, precos_1dia = _base_fixtures()
    cambio_3dias = pd.DataFrame(
        [
            {"data": date(2026, 10, 9), "data_ptax": date(2026, 10, 9), "cotacao_compra": 5.00, "cotacao_venda": 5.00, "taxa_cdi": 0.05},
            {"data": date(2026, 10, 10), "data_ptax": date(2026, 10, 9), "cotacao_compra": 5.00, "cotacao_venda": 5.00, "taxa_cdi": 0.0},   # sábado
            {"data": date(2026, 10, 12), "data_ptax": date(2026, 10, 9), "cotacao_compra": 5.00, "cotacao_venda": 5.00, "taxa_cdi": 0.05},  # dia útil
        ]
    )
    # No dia 10/10, produto 1 (selado) fica sem preço -> deve carregar o preço do dia 09/10
    precos_3dias = pd.concat(
        [
            precos_1dia,
            pd.DataFrame(
                [
                    {"data": date(2026, 10, 10), "product_id": 2, "group_id": 24073, "acabamento": "Holofoil", "market_price": 18.0, "cotacao_venda": 5.00},
                    {"data": date(2026, 10, 12), "product_id": 1, "group_id": 24073, "acabamento": "Normal", "market_price": 100.0, "cotacao_venda": 5.00},
                ]
            ),
        ],
        ignore_index=True,
    )

    diario, _ = simulate_portfolios(precos_3dias, dim_prod, cambio_3dias, group_id=24073)

    # CDI no sábado (10/10) deve ser igual ao do dia 09/10 (R$ 1.000,00) e só crescer no dia útil 12/10
    cdi = diario[diario["carteira"] == "cdi"].sort_values("data").reset_index(drop=True)
    assert cdi.loc[0, "valor_brl"] == 1000.0
    assert cdi.loc[1, "valor_brl"] == 1000.0
    assert round(float(cdi.loc[2, "valor_brl"]), 4) == 1000.5

    # Selado no dia 10/10 deve sinalizar preço carregado = True
    sel_d2 = diario[(diario["carteira"] == "selado") & (diario["data"] == date(2026, 10, 10))].iloc[0]
    assert bool(sel_d2["usou_preco_carregado"]) is True