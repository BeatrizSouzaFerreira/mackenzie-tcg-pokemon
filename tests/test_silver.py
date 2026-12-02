import io
import json
from datetime import date

import pyarrow.parquet as pq
import pytest
from pydantic import ValidationError

from src.config import Settings
from src.schemas import PrecoDiarioSilver, ProdutoSilver
from src.silver import build_preco_diario


class FakeStorageSilver:
    def __init__(self, initial: dict[str, bytes]) -> None:
        self.objects = dict(initial)

    def list_keys(self, prefix: str) -> list[str]:
        return sorted(k for k in self.objects if k.startswith(prefix))

    def download_bytes(self, key: str) -> bytes:
        return self.objects[key]

    def upload_bytes(self, key: str, data: bytes, content_type: str = "") -> None:
        self.objects[key] = data


def test_preco_nulo_permanece_nulo_e_nao_vira_zero():
    modelo = PrecoDiarioSilver(
        data=date(2026, 12, 2),
        product_id=1001,
        group_id=24073,
        acabamento="Holofoil",
        market_price=None,
        low_price=1.5,
        mid_price=2.0,
        high_price=3.0,
        chave_raw="raw/tcgplayer/group_id=24073/data=2026-12-02/prices.json",
    )
    assert modelo.market_price is None


def test_preco_negativo_rejeitado_pelo_pydantic():
    with pytest.raises(ValidationError):
        PrecoDiarioSilver(
            data=date(2026, 12, 2),
            product_id=1001,
            group_id=24073,
            acabamento="Normal",
            market_price=-5.0,
            chave_raw="raw/test.json",
        )


def test_produto_rejeita_tipo_invalido():
    with pytest.raises(ValidationError):
        ProdutoSilver(
            product_id=1,
            group_id=24073,
            nome="Pikachu",
            tipo_produto="acessorio",  # só aceita 'carta' ou 'selado'
        )


def test_silver_envia_registro_invalido_para_quarentena_e_mantem_validos():
    raw_key = "raw/tcgplayer/group_id=24073/data=2026-12-02/prices.json"
    payload = {
        "results": [
            {"productId": 10, "subTypeName": "Holofoil", "marketPrice": None, "lowPrice": 2.0},
            {"productId": 20, "subTypeName": "Normal", "marketPrice": -9.99},  # inválido!
        ]
    }
    storage = FakeStorageSilver({raw_key: json.dumps(payload).encode("utf-8")})
    settings = Settings("https://fake", "u", "p", "us-east-1", "tcg", group_id=24073)

    build_preco_diario(settings, storage)

    silver_key = "silver/preco_diario/group_id=24073/data=2026-12-02/preco.parquet"
    quarentena_key = "quarentena/group_id=24073/preco_diario/erros.json"

    assert silver_key in storage.objects
    assert quarentena_key in storage.objects

    df = pq.read_table(io.BytesIO(storage.objects[silver_key])).to_pandas()
    assert len(df) == 1
    assert int(df.iloc[0]["product_id"]) == 10
    assert df["market_price"].isna().iloc[0]

    erros = json.loads(storage.objects[quarentena_key].decode("utf-8"))
    assert len(erros) == 1
    assert erros[0]["registro"]["productId"] == 20