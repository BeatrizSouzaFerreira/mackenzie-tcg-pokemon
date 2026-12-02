import io
import json
import logging
import re
from datetime import date, datetime
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
from pydantic import ValidationError

from src.config import Settings, load_settings
from src.schemas import (
    CambioDiarioSilver,
    CdiDiarioSilver,
    ColecaoSilver,
    PrecoDiarioSilver,
    ProdutoSilver,
)
from src.storage import LakeStorage

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)

DATE_PATTERN = re.compile(r"data=(\d{4}-\d{2}-\d{2})")

SCHEMA_COLECAO = pa.schema(
    [
        ("group_id", pa.int32()),
        ("nome", pa.string()),
        ("sigla", pa.string()),
        ("data_lancamento", pa.date32()),
        ("responsavel", pa.string()),
    ]
)

SCHEMA_PRODUTO = pa.schema(
    [
        ("product_id", pa.int32()),
        ("group_id", pa.int32()),
        ("nome", pa.string()),
        ("tipo_produto", pa.string()),
        ("raridade", pa.string()),
        ("numero", pa.string()),
        ("image_url", pa.string()),
        ("url", pa.string()),
    ]
)

SCHEMA_PRECO = pa.schema(
    [
        ("data", pa.date32()),
        ("product_id", pa.int32()),
        ("group_id", pa.int32()),
        ("acabamento", pa.string()),
        ("market_price", pa.float64()),
        ("low_price", pa.float64()),
        ("mid_price", pa.float64()),
        ("high_price", pa.float64()),
        ("moeda", pa.string()),
        ("fonte", pa.string()),
        ("chave_raw", pa.string()),
    ]
)

SCHEMA_CAMBIO = pa.schema(
    [
        ("data", pa.date32()),
        ("cotacao_compra", pa.float64()),
        ("cotacao_venda", pa.float64()),
        ("data_hora_cotacao", pa.timestamp("us")),
        ("boletim", pa.string()),
        ("chave_raw", pa.string()),
    ]
)

SCHEMA_CDI = pa.schema(
    [
        ("data", pa.date32()),
        ("taxa_dia", pa.float64()),
        ("chave_raw", pa.string()),
    ]
)


def extract_date_from_key(key: str) -> date:
    match = DATE_PATTERN.search(key)
    if not match:
        raise ValueError(f"Não foi possível extrair data da chave: {key}")
    return date.fromisoformat(match.group(1))


def to_parquet_bytes(rows: list[dict[str, Any]], schema: pa.Schema) -> bytes:
    if rows:
        table = pa.Table.from_pylist(rows, schema=schema)
    else:
        table = pa.Table.from_pydict({f.name: [] for f in schema}, schema=schema)
    buf = io.BytesIO()
    pq.write_table(table, buf)
    return buf.getvalue()


def write_quarentena(
    storage: LakeStorage,
    group_id: int,
    tabela: str,
    erros: list[dict[str, Any]],
) -> None:
    if not erros:
        return
    key = f"quarentena/group_id={group_id}/{tabela}/erros.json"
    storage.upload_bytes(
        key,
        json.dumps(erros, ensure_ascii=False, indent=2, default=str).encode("utf-8"),
        content_type="application/json",
    )
    logger.warning(
        "[QUARENTENA] %s: %d registros inválidos gravados em %s",
        tabela,
        len(erros),
        key,
    )


def parse_extended_data(extended_data: list[dict[str, Any]] | None) -> dict[str, str]:
    parsed: dict[str, str] = {}
    for item in extended_data or []:
        name = str(item.get("name", "")).strip()
        value = item.get("value")
        if name and value is not None:
            parsed[name] = str(value).strip()
    return parsed


def classify_product_type(ext: dict[str, str]) -> str:
    # Cartas avulsas no TCGCSV possuem Number, Card Type, HP ou Rarity em extendedData
    if any(k in ext for k in ("Number", "Card Type", "HP", "Stage", "Rarity")):
        return "carta"
    return "selado"


def build_colecao(settings: Settings, storage: LakeStorage) -> None:
    gid = settings.group_id
    record = ColecaoSilver(
        group_id=gid,
        nome=settings.collection_name,
        sigla=settings.collection_sigla,
        data_lancamento=date.fromisoformat(settings.collection_release_date),
        responsavel=settings.responsavel,
    )
    key = f"silver/colecao/group_id={gid}/colecao.parquet"
    storage.upload_bytes(key, to_parquet_bytes([record.model_dump()], SCHEMA_COLECAO))
    logger.info("[OK] Silver colecao gravada: %s (1 registro)", key)


def build_produto(settings: Settings, storage: LakeStorage) -> None:
    gid = settings.group_id
    prefix = f"raw/tcgplayer/group_id={gid}/"
    product_keys = [k for k in storage.list_keys(prefix) if k.endswith("/products.json")]

    produtos_por_id: dict[int, dict[str, Any]] = {}
    quarentena: list[dict[str, Any]] = []

    for raw_key in product_keys:
        payload = json.loads(storage.download_bytes(raw_key).decode("utf-8"))
        items = payload.get("results", payload) if isinstance(payload, dict) else payload
        for item in items:
            ext = parse_extended_data(item.get("extendedData"))
            try:
                model = ProdutoSilver(
                    product_id=int(item["productId"]),
                    group_id=gid,
                    nome=str(item.get("name", "")).strip(),
                    tipo_produto=classify_product_type(ext),
                    raridade=ext.get("Rarity"),
                    numero=ext.get("Number"),
                    image_url=item.get("imageUrl"),
                    url=item.get("url"),
                )
                produtos_por_id[model.product_id] = model.model_dump()
            except (ValidationError, KeyError, TypeError, ValueError) as exc:
                quarentena.append({"chave_raw": raw_key, "registro": item, "motivo": str(exc)})

    write_quarentena(storage, gid, "produto", quarentena)
    rows = sorted(produtos_por_id.values(), key=lambda r: r["product_id"])
    key = f"silver/produto/group_id={gid}/produto.parquet"
    storage.upload_bytes(key, to_parquet_bytes(rows, SCHEMA_PRODUTO))
    logger.info(
        "[OK] Silver produto gravada: %s (%d válidos, %d quarentena)",
        key,
        len(rows),
        len(quarentena),
    )


def build_preco_diario(settings: Settings, storage: LakeStorage) -> None:
    gid = settings.group_id
    prefix = f"raw/tcgplayer/group_id={gid}/"
    price_keys = [k for k in storage.list_keys(prefix) if k.endswith("/prices.json")]

    total_quarentena: list[dict[str, Any]] = []

    for raw_key in price_keys:
        ref_date = extract_date_from_key(raw_key)
        payload = json.loads(storage.download_bytes(raw_key).decode("utf-8"))
        items = payload.get("results", payload) if isinstance(payload, dict) else payload

        dedup: dict[tuple[int, str], dict[str, Any]] = {}
        for item in items:
            try:
                model = PrecoDiarioSilver(
                    data=ref_date,
                    product_id=int(item["productId"]),
                    group_id=gid,
                    acabamento=str(item.get("subTypeName") or "Normal").strip(),
                    market_price=item.get("marketPrice"),
                    low_price=item.get("lowPrice"),
                    mid_price=item.get("midPrice"),
                    high_price=item.get("highPrice"),
                    moeda="USD",
                    fonte="tcgcsv",
                    chave_raw=raw_key,
                )
                dedup[(model.product_id, model.acabamento)] = model.model_dump()
            except (ValidationError, KeyError, TypeError, ValueError) as exc:
                total_quarentena.append(
                    {"chave_raw": raw_key, "registro": item, "motivo": str(exc)}
                )

        rows = list(dedup.values())
        silver_key = f"silver/preco_diario/group_id={gid}/data={ref_date.isoformat()}/preco.parquet"
        storage.upload_bytes(silver_key, to_parquet_bytes(rows, SCHEMA_PRECO))
        logger.info("[OK] Silver preco_diario gravada: %s (%d linhas)", silver_key, len(rows))

    write_quarentena(storage, gid, "preco_diario", total_quarentena)


def build_cambio_diario(settings: Settings, storage: LakeStorage) -> None:
    gid = settings.group_id
    prefix = f"raw/bcb_ptax/group_id={gid}/"
    ptax_keys = [k for k in storage.list_keys(prefix) if k.endswith("/cotacao.json")]

    por_data: dict[date, dict[str, Any]] = {}
    quarentena: list[dict[str, Any]] = []

    for raw_key in ptax_keys:
        ref_date = extract_date_from_key(raw_key)
        payload = json.loads(storage.download_bytes(raw_key).decode("utf-8"))
        boletins = payload.get("value", []) if isinstance(payload, dict) else []

        fechamentos = [
            b for b in boletins
            if "fechamento" in str(b.get("tipoBoletim", "")).lower()
        ]
        for item in fechamentos:
            try:
                dt_str = str(item["dataHoraCotacao"]).strip().replace(" ", "T")
                dt_cotacao = datetime.fromisoformat(dt_str)
                model = CambioDiarioSilver(
                    data=ref_date,
                    cotacao_compra=float(item["cotacaoCompra"]),
                    cotacao_venda=float(item["cotacaoVenda"]),
                    data_hora_cotacao=dt_cotacao,
                    boletim="Fechamento",
                    chave_raw=raw_key,
                )
                por_data[model.data] = model.model_dump()
            except (ValidationError, KeyError, TypeError, ValueError) as exc:
                quarentena.append({"chave_raw": raw_key, "registro": item, "motivo": str(exc)})

    write_quarentena(storage, gid, "cambio_diario", quarentena)
    rows = [por_data[d] for d in sorted(por_data)]
    key = f"silver/cambio_diario/group_id={gid}/cambio.parquet"
    storage.upload_bytes(key, to_parquet_bytes(rows, SCHEMA_CAMBIO))
    logger.info(
        "[OK] Silver cambio_diario gravada: %s (%d dias úteis, %d quarentena)",
        key,
        len(rows),
        len(quarentena),
    )


def build_cdi_diario(settings: Settings, storage: LakeStorage) -> None:
    gid = settings.group_id
    prefix = f"raw/bcb_cdi/group_id={gid}/"
    cdi_keys = [k for k in storage.list_keys(prefix) if k.endswith("/cdi.json")]

    por_data: dict[date, dict[str, Any]] = {}
    quarentena: list[dict[str, Any]] = []

    for raw_key in cdi_keys:
        payload = json.loads(storage.download_bytes(raw_key).decode("utf-8"))
        items = payload if isinstance(payload, list) else []
        for item in items:
            try:
                dt_cdi = datetime.strptime(str(item["data"]), "%d/%m/%Y").date()
                taxa = float(str(item["valor"]).replace(",", "."))
                model = CdiDiarioSilver(
                    data=dt_cdi,
                    taxa_dia=taxa,
                    chave_raw=raw_key,
                )
                por_data[model.data] = model.model_dump()
            except (ValidationError, KeyError, TypeError, ValueError) as exc:
                quarentena.append({"chave_raw": raw_key, "registro": item, "motivo": str(exc)})

    write_quarentena(storage, gid, "cdi_diario", quarentena)
    rows = [por_data[d] for d in sorted(por_data)]
    key = f"silver/cdi_diario/group_id={gid}/cdi.parquet"
    storage.upload_bytes(key, to_parquet_bytes(rows, SCHEMA_CDI))
    logger.info(
        "[OK] Silver cdi_diario gravada: %s (%d dias úteis, %d quarentena)",
        key,
        len(rows),
        len(quarentena),
    )


def rebuild_silver(settings: Settings, storage: LakeStorage) -> None:
    build_colecao(settings, storage)
    build_produto(settings, storage)
    build_preco_diario(settings, storage)
    build_cambio_diario(settings, storage)
    build_cdi_diario(settings, storage)


def main() -> None:
    settings = load_settings()
    storage = LakeStorage(settings)
    logger.info("Reconstruindo camada Silver para group_id=%d...", settings.group_id)
    rebuild_silver(settings, storage)
    logger.info("Camada Silver atualizada com sucesso.")


if __name__ == "__main__":
    main()