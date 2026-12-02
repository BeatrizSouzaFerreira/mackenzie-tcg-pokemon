from datetime import date, datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field


class ColecaoSilver(BaseModel):
    group_id: int
    nome: str = Field(min_length=1)
    sigla: str = Field(min_length=1)
    data_lancamento: date
    responsavel: str = Field(min_length=1)


class ProdutoSilver(BaseModel):
    product_id: int
    group_id: int
    nome: str = Field(min_length=1)
    tipo_produto: Literal["carta", "selado"]
    raridade: Optional[str] = None
    numero: Optional[str] = None
    image_url: Optional[str] = None
    url: Optional[str] = None


class PrecoDiarioSilver(BaseModel):
    data: date
    product_id: int
    group_id: int
    acabamento: str = Field(min_length=1)
    market_price: Optional[float] = Field(default=None, ge=0)
    low_price: Optional[float] = Field(default=None, ge=0)
    mid_price: Optional[float] = Field(default=None, ge=0)
    high_price: Optional[float] = Field(default=None, ge=0)
    moeda: str = "USD"
    fonte: str = "tcgcsv"
    chave_raw: str = Field(min_length=1)


class CambioDiarioSilver(BaseModel):
    data: date
    cotacao_compra: float = Field(gt=0)
    cotacao_venda: float = Field(gt=0)
    data_hora_cotacao: datetime
    boletim: Literal["Fechamento"] = "Fechamento"
    chave_raw: str = Field(min_length=1)


class CdiDiarioSilver(BaseModel):
    data: date
    taxa_dia: float = Field(ge=0)
    chave_raw: str = Field(min_length=1)